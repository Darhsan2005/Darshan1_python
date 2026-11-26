"""Air Sketch AI - draw in the air, get a 3D model. Single-file Flask app.
Run:  python app.py   then open http://127.0.0.1:5000 in Chrome.
Key:  set GEMINI_API_KEY (Windows: setx GEMINI_API_KEY "your-key", then reopen terminal).
Optional: GEMINI_MODEL overrides the default model name.
"""
import base64
import io
import json
import os
import re
import threading
import time

import subprocess
import sys


def _bootstrap():
    """Install missing packages automatically, so no requirements.txt is needed."""
    for module, package in (("flask", "Flask"), ("PIL", "Pillow"), ("requests", "requests")):
        try:
            __import__(module)
        except ImportError:
            print("Installing %s ..." % package)
            subprocess.check_call([sys.executable, "-m", "pip", "install", package])


_bootstrap()

import requests  # noqa: E402
from flask import Flask, jsonify, render_template_string, request  # noqa: E402
from PIL import Image  # noqa: E402

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

MODEL = os.environ.get("GEMINI_MODEL", "").strip()  # optional override; empty = auto-detect
MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
busy_lock = threading.Lock()  # blocks duplicate Generate requests

PROMPT = """You are a 3D modeling assistant. The image is a rough black-line sketch of ONE object on white.
Rebuild it from these primitives only: box, sphere, cylinder, cone, torus.
Coordinates: Y is up, X right, Z toward the viewer. The whole object should fit roughly within 4 units.
Use at most 12 parts. Place parts so they touch or overlap like the sketch.
Return ONLY JSON, no markdown, in this exact shape:
{"name":"short object name","parts":[{"name":"part","type":"box|sphere|cylinder|cone|torus",
"size":{...},"position":[x,y,z],"rotation":[degX,degY,degZ],"material":"gold|bronze|copper|steel"}]}
size keys by type: box{width,height,depth}; sphere{radius}; cylinder{radiusTop,radiusBottom,height};
cone{radius,height}; torus{radius,tube}. If the sketch is unrecognizable, still return your best simple guess."""

SIZE_DEFAULTS = {
    "box": {"width": 1, "height": 1, "depth": 1},
    "sphere": {"radius": 0.5},
    "cylinder": {"radiusTop": 0.5, "radiusBottom": 0.5, "height": 1},
    "cone": {"radius": 0.5, "height": 1},
    "torus": {"radius": 0.5, "tube": 0.15},
}
MATERIALS = {"gold", "bronze", "copper", "steel"}


class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def num(value, default, lo, hi):
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = default
    return max(lo, min(hi, v))


def vec3(value, lo, hi):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        value = [0, 0, 0]
    return [num(v, 0, lo, hi) for v in value]


def prepare_image(data_url):
    """Decode, check for content, crop to the drawing, shrink, return JPEG base64."""
    try:
        raw = base64.b64decode(data_url.split(",", 1)[-1])
        img = Image.open(io.BytesIO(raw)).convert("L")
    except Exception:
        raise AppError("The captured image could not be read. Try drawing again.")
    dark_pixels = sum(img.histogram()[:128])
    if dark_pixels < 150:
        raise AppError("The canvas is empty. Draw an object with your index finger first.")
    box = img.point(lambda p: 255 if p < 128 else 0).getbbox()
    m = 30
    img = img.crop((max(0, box[0] - m), max(0, box[1] - m),
                    min(img.width, box[2] + m), min(img.height, box[3] + m)))
    img.thumbnail((512, 512))
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=80)
    return base64.b64encode(out.getvalue()).decode()


_model_cache = {"t": 0.0, "names": []}
# Prefer current stable Flash models. Retired/legacy 2.5 IDs are not selected.
PREFERRED = [
    "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.6-flash",
    "gemini-3.5-flash", "gemini-flash-lite-latest", "gemini-flash-latest",
]
TOTAL_BUDGET = 75  # seconds for the whole Gemini step (the browser waits 100)


def model_version(n):
    v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
    return float(v.group(1)) if v else 0.0


def pick_models(key):
    """Ask Google which models this key can use, so we never depend on a guessed model name."""
    if _model_cache["names"] and time.time() - _model_cache["t"] < 3600:
        return _model_cache["names"]
    names = []
    try:
        r = requests.get(MODELS_URL, params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=(6, 12))
        if r.status_code == 200:
            for m in r.json().get("models", []):
                n = m.get("name", "").replace("models/", "")
                if ("generateContent" in m.get("supportedGenerationMethods", []) and "flash" in n
                        and not re.search(r"image|tts|live|audio|embed|robotics|computer|thinking-exp", n)):
                    names.append(n)
    except (requests.exceptions.RequestException, ValueError):
        pass

    # Ignore legacy IDs even if the model-list endpoint still advertises them.
    names = [n for n in set(names) if not n.startswith("gemini-2.5-")]
    def rank(n):
        pref = PREFERRED.index(n) if n in PREFERRED else len(PREFERRED)
        return (pref, "preview" in n or "exp" in n, -model_version(n), "lite" not in n)

    if names:
        names = sorted(names, key=rank)[:8]
        _model_cache.update(t=time.time(), names=names)
        print("[Gemini] models to try:", ", ".join(names))
        return names
    return ["gemini-3.5-flash-lite", "gemini-3.8-flash"]


def thinking_config(model):
    """No thinking configuration: avoids model-specific INVALID_ARGUMENT errors."""
    return {}


def read_reply(r):
    try:
        data = r.json()
        if data.get("promptFeedback", {}).get("blockReason"):
            raise AppError("Gemini blocked this sketch. Try a different drawing.", 422)
        parts = data["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except AppError:
        raise
    except (ValueError, KeyError, IndexError, TypeError):
        raise AppError("Gemini returned an empty or unexpected response. Try again.", 502)


def call_gemini(image_b64):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise AppError("GEMINI_API_KEY is not set on the server. See the setup guide.", 500)

    models = ([MODEL] if MODEL else []) + [m for m in pick_models(key) if m != MODEL]
    started = time.monotonic()
    last_error = "no response"
    quota_errors = []

    for model in models:
        use_json = True
        for attempt in range(2):
            remaining = TOTAL_BUDGET - (time.monotonic() - started)
            if remaining < 6:
                break

            generation_config = {"temperature": 0.2, "maxOutputTokens": 2048}
            if use_json:
                generation_config["responseMimeType"] = "application/json"

            body = {
                "contents": [{"parts": [
                    {"text": PROMPT},
                    {"inline_data": {"mime_type": "image/jpeg", "data": image_b64}},
                ]}],
                "generationConfig": generation_config,
            }

            t0 = time.monotonic()
            try:
                r = requests.post(
                    ENDPOINT.format(model), json=body,
                    timeout=(6, min(25, remaining)),
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                )
            except requests.exceptions.Timeout:
                last_error = "%s timed out" % model
                print("[Gemini] %s timed out after %.1fs" % (model, time.monotonic() - t0))
                break
            except requests.exceptions.RequestException as e:
                print("[Gemini] network error:", e)
                raise AppError("Could not reach Gemini. Check your internet, VPN or firewall.", 502)

            if r.status_code == 200:
                print("[Gemini] %s answered in %.1fs" % (model, time.monotonic() - t0))
                return read_reply(r)

            try:
                detail = r.json().get("error", {}).get("message", "")
            except (ValueError, AttributeError):
                detail = r.text[:300]
            low = detail.lower()
            print("[Gemini] %s -> HTTP %d %s" % (model, r.status_code, detail[:300]))

            if r.status_code in (401, 403) or "api key" in low:
                raise AppError(
                    "Gemini rejected the API key. Check that the key is valid and the Generative Language API is enabled.",
                    401,
                )
            if r.status_code == 404:
                last_error = "%s is not available for this API key" % model
                break
            if r.status_code == 429:
                quota_errors.append("%s: %s" % (model, detail[:180]))
                last_error = "%s quota/rate limited" % model
                break
            if r.status_code == 400 and use_json:
                # Retry the same model without the optional JSON-mode setting.
                use_json = False
                continue
            if r.status_code == 400:
                last_error = "%s rejected the request: %s" % (model, detail[:180])
                break
            if r.status_code >= 500:
                last_error = "%s returned HTTP %d" % (model, r.status_code)
                time.sleep(1)
                continue
            last_error = "%s returned HTTP %d: %s" % (model, r.status_code, detail[:180])
            break

    if quota_errors:
        raise AppError(
            "Gemini API quota/rate limit is exhausted for the available models. "
            "This is an API-project quota/billing limit, not a Flask code error. "
            "Check AI Studio Usage and Billing, wait for quota reset, or enable billing. "
            "Details: " + quota_errors[0],
            429,
        )
    raise AppError(
        "Gemini could not generate the model (%s). Check the terminal output and selected model."
        % last_error,
        502,
    )


def parse_and_validate(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except ValueError:
        raise AppError("Gemini returned invalid JSON. Try drawing more clearly and generate again.", 502)
    if isinstance(data, list):
        data = {"parts": data}
    if not isinstance(data, dict) or not isinstance(data.get("parts"), list):
        raise AppError("Gemini's answer did not contain a list of parts.", 502)
    parts = []
    for p in data["parts"][:30]:
        if not isinstance(p, dict):
            continue
        t = str(p.get("type", "")).lower()
        if t not in SIZE_DEFAULTS:
            continue
        sz = p.get("size") if isinstance(p.get("size"), dict) else {}
        size = {k: num(sz.get(k), d, 0.05, 10) for k, d in SIZE_DEFAULTS[t].items()}
        mat = str(p.get("material", "gold")).lower()
        parts.append({"name": str(p.get("name", t))[:40], "type": t, "size": size,
                      "position": vec3(p.get("position"), -10, 10),
                      "rotation": vec3(p.get("rotation"), -360, 360),
                      "material": mat if mat in MATERIALS else "gold"})
    if not parts:
        raise AppError("Gemini did not return any supported shapes. Try a simpler drawing.", 502)
    return {"name": str(data.get("name", "Sketch"))[:50], "parts": parts}


@app.route("/api/status")
def status():
    return jsonify(ai_configured=bool(os.environ.get("GEMINI_API_KEY", "").strip()), model=MODEL)


@app.route("/api/generate", methods=["POST"])
def generate():
    if not busy_lock.acquire(blocking=False):
        return jsonify(ok=False, error="A model is already being generated. Please wait."), 429
    try:
        payload = request.get_json(silent=True) or {}
        if not payload.get("image"):
            raise AppError("No image received.")
        result = parse_and_validate(call_gemini(prepare_image(payload["image"])))
        return jsonify(ok=True, **result)
    except AppError as e:
        return jsonify(ok=False, error=e.message), e.status
    except Exception:
        app.logger.exception("Unexpected error")
        return jsonify(ok=False, error="Unexpected server error. Check the terminal for details."), 500
    finally:
        busy_lock.release()


@app.route("/")
def index():
    return render_template_string(PAGE)


PAGE = r"""{% raw %}<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Air Sketch AI</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Manrope:wght@400;500;600&display=swap" rel="stylesheet">
<style>
:root{--bg:#100f0d;--graphite:#1c1a17;--panel:rgba(34,31,27,.62);--line:rgba(217,183,121,.22);
--gold:#d9b779;--gold-hi:#f1dba6;--bronze:#9a6b3f;--copper:#b5704a;--ivory:#f2ead8;--mute:#a79d89;--bad:#d9806a}
*{box-sizing:border-box;margin:0}
html,body{height:100%}
body{background:radial-gradient(900px 500px at 15% -10%,rgba(181,112,74,.18),transparent 60%),
radial-gradient(900px 600px at 100% 110%,rgba(217,183,121,.12),transparent 60%),var(--bg);
color:var(--ivory);font:400 15px/1.5 Manrope,Segoe UI,sans-serif;display:flex;flex-direction:column;min-height:100vh}
header{display:flex;justify-content:space-between;align-items:center;padding:18px 28px;border-bottom:1px solid var(--line)}
.logo{font:600 28px Cormorant Garamond,Georgia,serif;letter-spacing:.14em;color:var(--gold-hi)}
.sub{color:var(--mute);font-size:13px;margin-top:-2px}
.ind{display:flex;gap:22px;font-size:13px;color:var(--mute)}
.ind span{display:flex;align-items:center;gap:8px}
.dot{width:9px;height:9px;border-radius:50%;background:#5b544a;transition:.3s}
.dot.on{background:var(--gold);box-shadow:0 0 10px rgba(217,183,121,.7)}
.dot.bad{background:var(--bad)}
main{flex:1;display:grid;grid-template-columns:minmax(340px,1fr) 1.3fr;gap:20px;padding:20px 28px}
.panel{background:var(--panel);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1px solid var(--line);
border-radius:16px;padding:16px;display:flex;flex-direction:column;gap:14px;box-shadow:0 20px 50px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,235,190,.06)}
h2{font:600 20px Cormorant Garamond,Georgia,serif;color:var(--gold-hi);letter-spacing:.04em}
.stage{position:relative;aspect-ratio:4/3;background:#0a0908;border-radius:12px;overflow:hidden;border:1px solid var(--line)}
.stage video,.stage canvas{position:absolute;inset:0;width:100%;height:100%}
video{transform:scaleX(-1);object-fit:cover;opacity:.55;filter:grayscale(.6) contrast(1.05)}
.idle{position:absolute;inset:0;display:grid;place-items:center;color:var(--mute);text-align:center;padding:20px;pointer-events:none}
.row{display:flex;gap:10px;flex-wrap:wrap}
button{font:500 14px Manrope,sans-serif;color:var(--ivory);background:rgba(255,235,190,.05);border:1px solid var(--line);
padding:10px 16px;border-radius:10px;cursor:pointer;transition:.2s}
button:hover:not(:disabled){border-color:var(--gold);background:rgba(217,183,121,.12)}
button:focus-visible{outline:2px solid var(--gold-hi);outline-offset:2px}
button:disabled{opacity:.45;cursor:not-allowed}
button.primary{background:linear-gradient(135deg,#e6c98c,#b5875a);color:#1a140c;border:0;font-weight:600}
button.primary:hover:not(:disabled){filter:brightness(1.08);background:linear-gradient(135deg,#f1dba6,#c0936a)}
.tips{color:var(--mute);font-size:13px;display:grid;gap:4px}
.tips b{color:var(--ivory);font-weight:500}
.view{flex:1;min-height:360px;position:relative;border-radius:12px;overflow:hidden;border:1px solid var(--line);
background:radial-gradient(circle at 50% 35%,#2a2620,#0d0c0a 75%)}
#vp{position:absolute;inset:0}
.tools{position:absolute;right:10px;top:10px;display:flex;gap:8px;z-index:2}
.statusbar{display:flex;align-items:center;gap:12px;padding:10px 14px;border:1px solid var(--line);border-radius:10px;background:rgba(0,0,0,.25)}
.bar{flex:0 0 70px;height:3px;background:#3a352d;border-radius:2px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--gold);transition:width .5s}
.statusbar.err{border-color:rgba(217,128,106,.55)}.statusbar.err .bar i{background:var(--bad)}
#msg{flex:1}
@media(max-width:980px){main{grid-template-columns:1fr}header{flex-direction:column;align-items:flex-start;gap:10px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
/* ---- polish layer: visual refinements only ---- */
body{background:
linear-gradient(rgba(217,183,121,.035) 1px,transparent 1px) 0 0/48px 48px,
linear-gradient(90deg,rgba(217,183,121,.035) 1px,transparent 1px) 0 0/48px 48px,
radial-gradient(900px 500px at 15% -10%,rgba(181,112,74,.22),transparent 60%),
radial-gradient(900px 600px at 100% 110%,rgba(217,183,121,.14),transparent 60%),var(--bg)}
header{position:relative;background:linear-gradient(180deg,rgba(255,235,190,.05),transparent)}
header::after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:1px;
background:linear-gradient(90deg,transparent,var(--gold),transparent);opacity:.65}
.brand{display:flex;align-items:center;gap:14px}
.mark{width:40px;height:40px;border-radius:11px;display:grid;place-items:center;font:600 22px Cormorant Garamond,Georgia,serif;
color:#1a140c;background:linear-gradient(135deg,#f6e7bd,#b5875a);box-shadow:0 6px 20px rgba(217,183,121,.28)}
.logo{background:linear-gradient(90deg,#f6e7bd,#d9b779 60%,#b5875a);-webkit-background-clip:text;background-clip:text;color:transparent}
.ind span{padding:6px 14px;border:1px solid var(--line);border-radius:999px;background:rgba(0,0,0,.28)}
.panel{position:relative;transition:border-color .3s,box-shadow .3s}
.panel::before{content:"";position:absolute;left:28px;right:28px;top:-1px;height:1px;
background:linear-gradient(90deg,transparent,rgba(241,219,166,.8),transparent)}
.panel:hover{border-color:rgba(217,183,121,.42)}
h2{display:flex;align-items:center;gap:10px;font-size:22px}
h2::before{content:"";width:22px;height:1px;background:var(--gold)}
.stage::before,.stage::after{content:"";position:absolute;width:24px;height:24px;z-index:3;pointer-events:none;border:2px solid var(--gold);opacity:.85}
.stage::before{left:10px;top:10px;border-right:0;border-bottom:0}
.stage::after{right:10px;bottom:10px;border-left:0;border-top:0}
button{letter-spacing:.02em}
button:active:not(:disabled){transform:translateY(1px)}
button.primary{box-shadow:0 8px 22px rgba(181,135,90,.3)}
.view::after{content:"";position:absolute;inset:0;pointer-events:none;z-index:1;box-shadow:inset 0 0 90px rgba(0,0,0,.55)}
#hint{padding:8px 12px;border-radius:8px;background:rgba(0,0,0,.28);border:1px solid var(--line);color:var(--gold-hi)}
.statusbar{background:rgba(0,0,0,.32);padding:12px 16px}
.bar{flex:0 0 130px;height:4px}
.bar i{box-shadow:0 0 8px rgba(217,183,121,.75)}
footer{padding:14px 28px 18px;text-align:center;color:var(--mute);font-size:12px;letter-spacing:.1em;border-top:1px solid var(--line)}
footer b{color:var(--gold);font-weight:500}
</style></head>
<body>
<header>
 <div class="brand"><div class="mark">A</div><div><div class="logo">AIR SKETCH AI</div><div class="sub">Creative Intelligence Studio</div></div></div>
 <div class="ind"><span><i class="dot" id="dCam"></i>Camera</span><span><i class="dot" id="dAI"></i>Gemini</span></div>
</header>
<main>
 <section class="panel">
  <h2>Air canvas</h2>
  <div class="stage">
   <video id="video" playsinline muted></video>
   <canvas id="draw" width="640" height="480"></canvas>
   <canvas id="hud" width="640" height="480"></canvas>
   <div class="idle" id="idle">Start the camera, then draw with your index finger.</div>
  </div>
  <div class="row">
   <button id="bCam" class="primary">Start Camera</button>
   <button id="bClear">Clear Canvas</button>
   <button id="bGen" class="primary" disabled>Generate 3D Model</button>
  </div>
  <div class="tips">
   <div><b>Draw:</b> raise only your index finger and move it.</div>
   <div><b>Lift pen:</b> make a fist or open your whole hand.</div>
   <div><b>Tip:</b> sketch one simple object, large and in good light.</div>
  </div>
  <div class="tips" id="hint">Camera is off.</div>
 </section>
 <section class="panel">
  <h2>3D studio</h2>
  <div class="view"><div id="vp"></div>
   <div class="tools"><button id="bReset">Reset 3D View</button><button id="bClr3d">Clear Model</button></div></div>
  <div class="statusbar" id="sb"><div class="bar"><i id="prog"></i></div><div id="msg">Waiting for drawing</div></div>
 </section>
</main>
<footer>POWERED BY <b>MEDIAPIPE</b> &nbsp;·&nbsp; <b>THREE.JS</b> &nbsp;·&nbsp; <b>GOOGLE GEMINI</b></footer>

<script src="https://cdn.jsdelivr.net/npm/@mediapipe/hands@0.4.1675469240/hands.js" crossorigin="anonymous"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js"></script>
<script>
const $ = id => document.getElementById(id);
const W = 640, H = 480;
const video = $('video'), dctx = $('draw').getContext('2d'), hctx = $('hud').getContext('2d');
let hands = null, stream = null, running = false, inFlight = false, lastT = 0;
let strokes = [], cur = null, sm = null, busy = false;

/* ---------- status ---------- */
const STEPS = {wait:['Waiting for drawing',0], cap:['Capturing sketch',15], send:['Sending to Gemini',35],
  ana:['Analyzing sketch',60], build:['Constructing 3D model',90], done:['Generation completed',100]};
function setStatus(k, text){
  const [t, p] = STEPS[k] || [text, 100];
  $('msg').textContent = text || t; $('prog').style.width = p + '%'; $('sb').classList.remove('err');
}
function setError(text){ $('msg').textContent = text; $('prog').style.width = '100%'; $('sb').classList.add('err'); }
const hint = t => { $('hint').textContent = t; };
function refreshButtons(){ $('bGen').disabled = busy || !strokes.some(s => s.length > 1); }

fetch('/api/status').then(r => r.json()).then(d => {
  $('dAI').className = 'dot ' + (d.ai_configured ? 'on' : 'bad');
  if (!d.ai_configured) setError('GEMINI_API_KEY is not set. Set it and restart the server.');
}).catch(() => $('dAI').className = 'dot bad');

/* ---------- camera + hand tracking ---------- */
async function startCam(){
  $('bCam').disabled = true;
  try {
    if (typeof Hands === 'undefined') throw new Error('MediaPipe failed to load. Check your internet connection and reload.');
    stream = await navigator.mediaDevices.getUserMedia({video:{width:W, height:H, frameRate:{ideal:30}}, audio:false});
    video.srcObject = stream; await video.play();
    if (!hands){
      hands = new Hands({locateFile: f => 'https://cdn.jsdelivr.net/npm/@mediapipe/hands@0.4.1675469240/' + f});
      hands.setOptions({maxNumHands:1, modelComplexity:0, minDetectionConfidence:.6, minTrackingConfidence:.5});
      hands.onResults(onHand);
    }
    running = true; $('idle').style.display = 'none'; $('dCam').className = 'dot on';
    $('bCam').textContent = 'Stop Camera'; hint('Looking for your hand…');
    requestAnimationFrame(loop);
  } catch (e) {
    $('dCam').className = 'dot bad';
    const denied = e.name === 'NotAllowedError' || e.name === 'SecurityError';
    const missing = e.name === 'NotFoundError';
    setError(denied ? 'Camera permission denied. Allow camera access in the browser address bar and retry.'
      : missing ? 'No camera found. Connect a webcam and retry.' : (e.message || 'Could not start the camera.'));
  }
  $('bCam').disabled = false;
}
function stopCam(){
  running = false; endStroke();
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null; video.srcObject = null; hctx.clearRect(0, 0, W, H);
  $('idle').style.display = ''; $('dCam').className = 'dot'; $('bCam').textContent = 'Start Camera'; hint('Camera is off.');
}
async function loop(t){
  if (!running) return;
  requestAnimationFrame(loop);
  if (t - lastT < 50 || inFlight || video.readyState < 2) return;   // ~20 fps cap keeps CPU low
  lastT = t; inFlight = true;
  try { await hands.send({image: video}); }
  catch (e) { running = false; stopCam(); setError('MediaPipe stopped unexpectedly. Reload the page and start the camera again.'); }
  inFlight = false;
}
function onHand(r){
  hctx.clearRect(0, 0, W, H);
  const lm = r.multiHandLandmarks && r.multiHandLandmarks[0];
  if (!lm){ endStroke(); sm = null; hint('No hand detected.'); return; }
  const x = (1 - lm[8].x) * W, y = lm[8].y * H;
  sm = sm ? {x: sm.x + (x - sm.x) * .55, y: sm.y + (y - sm.y) * .55} : {x, y};
  const pen = lm[8].y < lm[6].y && lm[12].y > lm[10].y && lm[16].y > lm[14].y && lm[20].y > lm[18].y;
  hctx.beginPath(); hctx.arc(sm.x, sm.y, pen ? 7 : 11, 0, 7);
  hctx.strokeStyle = pen ? '#f1dba6' : 'rgba(242,234,216,.7)'; hctx.lineWidth = 2; hctx.stroke();
  if (!pen){ endStroke(); hint('Pen up. Raise only your index finger to draw.'); return; }
  hint('Drawing…');
  if (!cur){ cur = []; strokes.push(cur); }
  const prev = cur[cur.length - 1];
  if (prev && Math.hypot(sm.x - prev.x, sm.y - prev.y) < 3) return;
  const p = {x: sm.x, y: sm.y}; cur.push(p);
  dctx.lineCap = dctx.lineJoin = 'round'; dctx.lineWidth = 5;
  dctx.strokeStyle = '#f1dba6'; dctx.shadowColor = 'rgba(217,183,121,.8)'; dctx.shadowBlur = 6;
  dctx.beginPath(); dctx.moveTo((prev || p).x, (prev || p).y); dctx.lineTo(p.x, p.y); dctx.stroke();
}
function endStroke(){ if (cur){ cur = null; refreshButtons(); } }
function clearCanvas(){
  strokes = []; cur = null; dctx.clearRect(0, 0, W, H); refreshButtons();
  if (!busy) setStatus('wait');
}
function captureImage(){   // black strokes on white: clearest input for the vision model
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, W, H);
  g.strokeStyle = '#000'; g.lineWidth = 8; g.lineCap = g.lineJoin = 'round';
  strokes.forEach(s => { g.beginPath(); s.forEach((p, i) => i ? g.lineTo(p.x, p.y) : g.moveTo(p.x, p.y)); g.stroke(); });
  return c.toDataURL('image/jpeg', .85);
}

/* ---------- Gemini request ---------- */
async function generate(){
  if (busy) return;
  if (!strokes.some(s => s.length > 1)){ setError('The canvas is empty. Draw an object first.'); return; }
  busy = true; refreshButtons(); setStatus('cap');
  const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), 100000);
  try {
    const img = captureImage(); setStatus('send');
    const req = fetch('/api/generate', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({image: img}), signal: ctrl.signal});
    setStatus('ana');
    const res = await req;
    const d = await res.json().catch(() => ({ok:false, error:'The server sent an unreadable response.'}));
    if (!d.ok) throw new Error(d.error || 'Generation failed.');
    setStatus('build'); buildModel(d.parts);
    setStatus('done', 'Generation completed: ' + d.name);
  } catch (e) {
    setError(e.name === 'AbortError' ? 'No answer from the server in time. Try again, or run "python app.py --test" in cmd.'
      : e instanceof TypeError ? 'Network error. Is the Flask server still running?' : e.message);
  } finally { clearTimeout(timer); busy = false; refreshButtons(); }
}

/* ---------- Three.js ---------- */
const MATS = {gold:{color:0xd9b779, roughness:.28}, bronze:{color:0x9a6b3f, roughness:.36},
  copper:{color:0xb5704a, roughness:.3}, steel:{color:0x8d8a85, roughness:.22}};
let renderer, scene, camera, controls, model = null, modelH = 2;
function initThree(){
  try {
    const vp = $('vp');
    renderer = new THREE.WebGLRenderer({antialias:true, alpha:true, powerPreference:'low-power'});
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.outputEncoding = THREE.sRGBEncoding;
    vp.appendChild(renderer.domElement);
    scene = new THREE.Scene(); camera = new THREE.PerspectiveCamera(40, 1, .1, 100);
    // studio reflections for metal: a few warm softboxes baked into an environment map
    const env = new THREE.Scene(); env.background = new THREE.Color(0x14120f);
    [[6,5,6,0xfff1d6,5],[-7,3,-3,0xd9a066,3],[0,9,0,0xffffff,4],[0,2,-8,0xb5704a,2]].forEach(([x,y,z,c,k]) => {
      const m = new THREE.Mesh(new THREE.BoxGeometry(5,5,.2), new THREE.MeshBasicMaterial({color:new THREE.Color(c).multiplyScalar(k)}));
      m.position.set(x,y,z); m.lookAt(0,0,0); env.add(m);
    });
    scene.environment = new THREE.PMREMGenerator(renderer).fromScene(env, .04).texture;
    const key = new THREE.DirectionalLight(0xfff0d0, 1.6); key.position.set(4,8,5); key.castShadow = true;
    key.shadow.mapSize.set(1024, 1024); Object.assign(key.shadow.camera, {left:-5, right:5, top:5, bottom:-5});
    scene.add(key, new THREE.HemisphereLight(0xffe9c4, 0x1a120a, .35));
    const ground = new THREE.Mesh(new THREE.PlaneGeometry(30,30), new THREE.ShadowMaterial({opacity:.4}));
    ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false; controls.minDistance = 2; controls.maxDistance = 20;
    controls.addEventListener('change', render);
    new ResizeObserver(() => {
      const w = vp.clientWidth, h = vp.clientHeight; if (!w || !h) return;
      renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); render();
    }).observe(vp);
    resetView();
  } catch (e) { setError('3D viewport failed to start. Enable hardware acceleration in Chrome or update your browser.'); }
}
const render = () => renderer && renderer.render(scene, camera);
function resetView(){
  if (!camera) return;
  camera.position.set(4.6, modelH * .9 + 1.5, 5.6); controls.target.set(0, modelH / 2, 0); controls.update(); render();
}
function clearModel(){
  if (!model) return;
  scene.remove(model);
  model.traverse(o => { if (o.isMesh){ o.geometry.dispose(); o.material.dispose(); } });
  model = null; modelH = 2; render();
}
function buildModel(parts){
  if (!renderer) throw new Error('The 3D viewport is not available in this browser.');
  clearModel(); model = new THREE.Group();
  parts.forEach(p => {
    const s = p.size; let g;
    if (p.type === 'box') g = new THREE.BoxGeometry(s.width, s.height, s.depth);
    else if (p.type === 'sphere') g = new THREE.SphereGeometry(s.radius, 40, 28);
    else if (p.type === 'cylinder') g = new THREE.CylinderGeometry(s.radiusTop, s.radiusBottom, s.height, 40);
    else if (p.type === 'cone') g = new THREE.ConeGeometry(s.radius, s.height, 40);
    else if (p.type === 'torus') g = new THREE.TorusGeometry(s.radius, s.tube, 24, 56);
    else return;
    const m = new THREE.Mesh(g, new THREE.MeshStandardMaterial(Object.assign({metalness:1}, MATS[p.material] || MATS.gold)));
    m.position.set(...p.position); m.rotation.set(...p.rotation.map(d => d * Math.PI / 180));
    m.castShadow = m.receiveShadow = true; model.add(m);
  });
  const b = new THREE.Box3().setFromObject(model), sz = b.getSize(new THREE.Vector3());
  model.scale.setScalar(3.2 / Math.max(sz.x, sz.y, sz.z, .01));
  b.setFromObject(model); const c = b.getCenter(new THREE.Vector3());
  model.position.set(-c.x, -b.min.y, -c.z);
  modelH = b.max.y - b.min.y; scene.add(model); resetView();
}

/* ---------- wiring ---------- */
$('bCam').onclick = () => running ? stopCam() : startCam();
$('bClear').onclick = clearCanvas;
$('bGen').onclick = generate;
$('bReset').onclick = resetView;
$('bClr3d').onclick = () => { clearModel(); resetView(); if (!busy) setStatus('wait'); };
window.addEventListener('beforeunload', stopCam);
initThree(); setStatus('wait');
</script>
</body></html>{% endraw %}"""

def self_test():
    """python app.py --test : checks key, network, and the speed of every candidate model."""
    from PIL import ImageDraw
    ensure_api_key()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    print("\n=== Air Sketch AI self-test ===")
    print("Key length:", len(key), "(0 means no key)")
    try:
        r = requests.get(MODELS_URL, params={"pageSize": 200}, headers={"x-goog-api-key": key}, timeout=(6, 15))
        print("Model list request: HTTP", r.status_code)
        if r.status_code != 200:
            print(r.text[:300])
            return
    except requests.exceptions.RequestException as e:
        print("Cannot reach Google:", e)
        print("Check internet, VPN, proxy or firewall, then try again.")
        return
    models = pick_models(key)
    print("Candidate models:", ", ".join(models))
    for m in models:
        t0 = time.monotonic()
        body = {"contents": [{"parts": [{"text": "Reply with the single word OK"}]}],
                "generationConfig": {"maxOutputTokens": 50}}
        try:
            r = requests.post(ENDPOINT.format(m), json=body, timeout=(6, 30),
                              headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            msg = "" if r.status_code == 200 else r.text[:160].replace("\n", " ")
            print("  text test  %-28s HTTP %d  %.1fs  %s" % (m, r.status_code, time.monotonic() - t0, msg))
        except requests.exceptions.RequestException as e:
            print("  text test  %-28s FAILED %.1fs  %s" % (m, time.monotonic() - t0, type(e).__name__))
    img = Image.new("RGB", (640, 480), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((220, 220, 420, 400), outline="black", width=8)
    d.polygon([(200, 220), (320, 110), (440, 220)], outline="black", width=8)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    print("\nEnd-to-end test with a drawn house sketch...")
    t0 = time.monotonic()
    try:
        res = parse_and_validate(call_gemini(prepare_image(url)))
        print("SUCCESS in %.1fs: %s with %d parts" % (time.monotonic() - t0, res["name"], len(res["parts"])))
    except AppError as e:
        print("FAILED after %.1fs: %s" % (time.monotonic() - t0, e.message))


def ensure_api_key():
    """Use env var, else a saved gemini_key.txt next to app.py, else ask once in the terminal."""
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return
    key_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gemini_key.txt")
    key = ""
    if os.path.exists(key_file):
        with open(key_file, encoding="utf-8") as f:
            key = f.read().strip()
    if not key:
        print("\nNo Gemini API key found.")
        print("Get a free one in about a minute: https://aistudio.google.com/apikey")
        key = input("Paste your key here and press Enter: ").strip()
        if key:
            with open(key_file, "w", encoding="utf-8") as f:
                f.write(key)
            print("Saved to gemini_key.txt (keep this file private).\n")
    if key:
        os.environ["GEMINI_API_KEY"] = key


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
        sys.exit(0)
    ensure_api_key()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)