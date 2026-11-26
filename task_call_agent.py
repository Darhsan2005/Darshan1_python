#!/usr/bin/env python3
"""
Task Call Agent - a task manager that PHONES YOU when you complete a task.

Run:   python task_call_agent.py
Open:  http://localhost:5050   (opens automatically)

Set these environment variables if you do not want to type them each time:
    TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM, MY_PHONE
    OLLAMA_MODEL  (optional, default llama3.2)

Python 3.8+, standard library only. Tasks are saved in tasks.json next to this
script. Your Twilio auth token is kept in memory only (never written to disk).
"""

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

HOST, PORT = "127.0.0.1", 5050
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")
DATA_FILE = Path(__file__).with_name("tasks.json")
PHONE_RE = re.compile(r"^\+\d{8,15}$")

LOCK = threading.Lock()
TASKS = []
CALLS = []
CFG = {
    "sid": os.environ.get("TWILIO_ACCOUNT_SID", ""),
    "token": os.environ.get("TWILIO_AUTH_TOKEN", ""),
    "from": os.environ.get("TWILIO_FROM", ""),
    "phone": os.environ.get("MY_PHONE", ""),
    "call_on_complete": True,
}


def load_data():
    try:
        saved = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        TASKS.extend(saved.get("tasks", []))
        if saved.get("phone") and not CFG["phone"]:
            CFG["phone"] = saved["phone"]
        if saved.get("from") and not CFG["from"]:
            CFG["from"] = saved["from"]
        CFG["call_on_complete"] = saved.get("call_on_complete", True)
    except (OSError, ValueError):
        pass


def save_data():
    try:
        DATA_FILE.write_text(json.dumps({
            "tasks": TASKS, "phone": CFG["phone"], "from": CFG["from"],
            "call_on_complete": CFG["call_on_complete"]}, indent=2), encoding="utf-8")
    except OSError:
        pass


def configured() -> bool:
    return all([CFG["sid"], CFG["token"], PHONE_RE.match(CFG["from"]), PHONE_RE.match(CFG["phone"])])


def log_call(task: str, ok: bool, detail: str):
    with LOCK:
        CALLS.insert(0, {"time": datetime.now().strftime("%d %b %H:%M:%S"),
                         "task": task, "ok": ok, "detail": detail})
        del CALLS[30:]


def clean_speech(text: str) -> str:
    text = re.sub(r"[*_#`>\[\]{}<]", "", text)
    text = re.sub(r"[^\w\s.,!?'%:;()\-/]", "", text)
    return re.sub(r"\s+", " ", text).strip()[:700]


def template_message(task: dict, remaining: list) -> str:
    msg = f"Hello! Great work. You have completed your task: {task['title']}."
    if task.get("notes"):
        msg += f" Your note on it was: {task['notes'][:120]}."
    if not remaining:
        msg += " You have no pending tasks left. Well done, enjoy your free time!"
    else:
        nxt = remaining[0]["title"]
        msg += f" You still have {len(remaining)} pending task{'s' if len(remaining) > 1 else ''}."
        msg += f" Your next task is: {nxt}. Keep going. Goodbye!"
    return msg


def ai_message(task: dict, remaining: list) -> str:
    pending = "; ".join(t["title"] for t in remaining[:4]) or "none"
    prompt = (
        "Write a short, warm, spoken phone message (maximum 70 words, plain text, no emojis, "
        "no lists) from a personal task assistant. Start with Hello. Congratulate the user on "
        "completing this task and talk briefly about it, then mention what is left.\n"
        f"Completed task: {task['title']}\nTask notes: {task.get('notes') or 'none'}\n"
        f"Pending tasks ({len(remaining)}): {pending}\nEnd with a friendly goodbye."
    )
    body = json.dumps({"model": OLLAMA_MODEL, "prompt": prompt, "stream": False}).encode()
    req = urllib.request.Request(OLLAMA_URL + "/api/generate", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            text = clean_speech(json.loads(r.read()).get("response", ""))
        if len(text) > 30:
            return text
    except Exception:
        pass
    return template_message(task, remaining)


def twilio_call(text: str):
    # Only <Say> is used: some TwiML verbs are blocked on Twilio trial accounts.
    twiml = ('<Response><Say voice="alice" language="en-IN">'
             + xml_escape(text) + "</Say></Response>")
    data = urllib.parse.urlencode({"To": CFG["phone"], "From": CFG["from"], "Twiml": twiml}).encode()
    url = f"https://api.twilio.com/2010-04-01/Accounts/{CFG['sid']}/Calls.json"
    req = urllib.request.Request(url, data)
    auth = base64.b64encode(f"{CFG['sid']}:{CFG['token']}".encode()).decode()
    req.add_header("Authorization", "Basic " + auth)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read())
            return True, f"Call placed (status: {out.get('status')}, id {out.get('sid', '')[:10]}...)"
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("message", str(e))
        except Exception:
            msg = str(e)
        return False, f"Twilio error: {msg}"
    except Exception as e:
        return False, f"Could not reach Twilio: {e}"


def call_about_task(task: dict, test: bool = False):
    with LOCK:
        remaining = [t for t in TASKS if not t["done"] and t["id"] != task["id"]]
    text = ("Hello! This is a test call from your task assistant. Everything is working."
            if test else ai_message(task, remaining))
    ok, detail = twilio_call(text)
    log_call(task["title"], ok, detail + (" | said: " + text if ok else ""))


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Task Call Agent</title>
<style>
:root{--bg1:#14213d;--bg2:#070b16;--card:#111827;--line:#26324a;--text:#f1f5f9;--muted:#94a3b8;
--purple:#a066ff;--teal:#34d3bd;--blue:#60a5fa;--red:#f87171;--amber:#fbbf24}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;color:var(--text);font-family:"Segoe UI",system-ui,Arial,sans-serif;
background:linear-gradient(135deg,var(--bg1),var(--bg2) 60%);background-attachment:fixed}
.wrap{max-width:1100px;margin:0 auto;padding:30px 24px 60px}
h1{margin:0;font-size:32px} .sub{color:var(--muted);margin:10px 0 24px}
.banner{background:#16315f;border:1px solid var(--line);border-radius:12px;padding:13px 18px;margin-bottom:18px}
.banner.err{background:#4a1b1b}
.grid{display:grid;grid-template-columns:1.4fr 1fr;gap:20px}
.card{background:rgba(17,24,39,.85);border:1px solid var(--line);border-radius:20px;padding:24px;margin-bottom:20px}
.card h2{margin:0 0 16px;font-size:19px}
input,textarea{width:100%;background:#0b1224;border:1px solid var(--line);border-radius:9px;color:#fff;
padding:11px;font-size:14px;margin-bottom:10px;font-family:inherit}
button{border:0;cursor:pointer;color:#fff;font-weight:600;font-size:14px;padding:11px 18px;border-radius:9px;
background:linear-gradient(90deg,#4f7cff,#a066ff)} button.alt{background:#1f2a44} button.ok{background:#14805f}
button.del{background:#3b1f26;padding:7px 11px} button:disabled{opacity:.6;cursor:wait}
.task{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid var(--line)}
.task:last-child{border-bottom:0} .t-title{font-weight:600;font-size:16px} .t-meta{color:var(--muted);font-size:13px;margin-top:3px}
.task.done .t-title{text-decoration:line-through;color:var(--muted)} .acts{display:flex;gap:8px}
.empty{color:var(--muted);padding:6px 0}
.row{display:flex;align-items:center;gap:8px;margin:6px 0 14px;font-size:14px} .row input{width:auto;margin:0}
.pill{font-size:12px;padding:3px 10px;border-radius:20px;margin-left:8px}
.pill.on{background:#0f3d33;color:var(--teal)} .pill.off{background:#4a1b1b;color:var(--red)}
.log{font-size:13px;padding:10px 0;border-bottom:1px solid var(--line);line-height:1.45;word-break:break-word}
.log b.ok{color:var(--teal)} .log b.bad{color:var(--red)} .hint{color:var(--muted);font-size:12px;margin-top:8px;line-height:1.5}
@media(max-width:850px){.grid{grid-template-columns:1fr}}
</style></head><body><div class="wrap">
<h1>&#128222; Task Call Agent</h1>
<div class="sub">Complete a task and your phone rings. The agent talks to you about what you just finished.</div>
<div class="banner" id="banner" style="display:none"></div>
<div class="grid">
  <div>
    <div class="card"><h2>Add a task</h2>
      <input id="title" placeholder="Task title (e.g. Submit assignment)" maxlength="120">
      <input id="notes" placeholder="Notes (optional, the agent may mention it)" maxlength="200">
      <input id="due" type="date">
      <button id="add">+ Add Task</button>
    </div>
    <div class="card"><h2>Your tasks <span id="count" class="pill on"></span></h2><div id="tasks"></div></div>
  </div>
  <div>
    <div class="card"><h2>Phone call settings <span id="cfgpill" class="pill off">Not set</span></h2>
      <input id="phone" placeholder="Your phone, e.g. +919876543210">
      <input id="from" placeholder="Twilio number, e.g. +1415XXXXXXX">
      <input id="sid" placeholder="Twilio Account SID (starts with AC)" autocomplete="off">
      <input id="token" type="password" placeholder="Twilio Auth Token" autocomplete="off">
      <div class="row"><input type="checkbox" id="coc" checked><label for="coc">Call me when I complete a task</label></div>
      <button id="save">Save settings</button> <button class="alt" id="test">Test call</button>
      <div class="hint">Leave SID/Token blank to keep what is saved. The token stays in memory only.</div>
    </div>
    <div class="card"><h2>Call log</h2><div id="calls"><div class="empty">No calls yet.</div></div></div>
  </div>
</div></div>
<script>
const $ = id => document.getElementById(id);
function el(tag, cls, text){const e=document.createElement(tag); if(cls)e.className=cls; if(text!==undefined)e.textContent=text; return e;}
async function api(path, body){
  const r = await fetch(path, body ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {});
  return r.json();
}
function banner(t, err){const b=$("banner"); b.style.display=t?"block":"none"; b.className="banner"+(err?" err":""); b.textContent=t||"";}

function render(s){
  const list=$("tasks"); list.innerHTML="";
  const open=s.tasks.filter(t=>!t.done).length;
  $("count").textContent = open + " pending";
  if(!s.tasks.length) list.append(el("div","empty","No tasks yet. Add your first one."));
  s.tasks.slice().sort((a,b)=>a.done-b.done).forEach(t=>{
    const row=el("div","task"+(t.done?" done":"")), left=el("div");
    left.append(el("div","t-title",t.title));
    let meta=[]; if(t.due)meta.push("Due "+t.due); if(t.notes)meta.push(t.notes); if(t.done)meta.push("Completed "+t.completed_at);
    if(meta.length) left.append(el("div","t-meta",meta.join("  |  ")));
    const acts=el("div","acts");
    if(!t.done){const b=el("button","ok","Complete"); b.onclick=()=>complete(t.id,b); acts.append(b);}
    const d=el("button","del","Delete"); d.onclick=async()=>{await api("/api/delete",{id:t.id}); load();}; acts.append(d);
    row.append(left,acts); list.append(row);
  });
  const c=s.cfg; $("cfgpill").textContent=c.configured?"Ready":"Not set";
  $("cfgpill").className="pill "+(c.configured?"on":"off");
  if(document.activeElement.id!=="phone") $("phone").value=c.phone;
  if(document.activeElement.id!=="from") $("from").value=c.from;
  $("sid").placeholder=c.has_sid?"Twilio SID saved (leave blank to keep)":"Twilio Account SID (starts with AC)";
  $("token").placeholder=c.has_token?"Auth token saved (leave blank to keep)":"Twilio Auth Token";
  $("coc").checked=c.call_on_complete;
  const log=$("calls"); log.innerHTML="";
  if(!s.calls.length) log.append(el("div","empty","No calls yet."));
  s.calls.forEach(x=>{
    const d=el("div","log"); d.append(el("b",x.ok?"ok":"bad",x.ok?"Call placed":"Failed"));
    d.append(document.createTextNode("  "+x.time+"  -  "+x.task)); d.append(el("div","t-meta",x.detail)); log.append(d);
  });
}
async function load(){render(await api("/api/state"));}

async function complete(id, btn){
  btn.disabled=true;
  const r=await api("/api/complete",{id});
  banner(r.message, !r.ok); load();
  setTimeout(load, 4000);
}
$("add").onclick=async()=>{
  const title=$("title").value.trim(); if(!title){banner("Enter a task title.",true);return;}
  await api("/api/add",{title,notes:$("notes").value.trim(),due:$("due").value});
  $("title").value="";$("notes").value="";$("due").value="";banner("");load();
};
$("title").addEventListener("keydown",e=>{if(e.key==="Enter")$("add").click();});
$("save").onclick=async()=>{
  const r=await api("/api/settings",{phone:$("phone").value.trim(),from:$("from").value.trim(),
    sid:$("sid").value.trim(),token:$("token").value.trim(),call_on_complete:$("coc").checked});
  $("sid").value="";$("token").value="";banner(r.message,!r.ok);load();
};
$("test").onclick=async()=>{const r=await api("/api/testcall",{});banner(r.message,!r.ok);setTimeout(load,4000);load();};
load(); setInterval(load,5000);
</script></body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(json.dumps(obj).encode(), "application/json", code)

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return {}

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            with LOCK:
                self._json({
                    "tasks": TASKS, "calls": CALLS,
                    "cfg": {"phone": CFG["phone"], "from": CFG["from"], "has_sid": bool(CFG["sid"]),
                            "has_token": bool(CFG["token"]), "configured": configured(),
                            "call_on_complete": CFG["call_on_complete"]}})
        else:
            self._send(b"Not found", "text/plain", 404)

    def do_POST(self):
        d = self._body()
        if self.path == "/api/add":
            title = str(d.get("title", "")).strip()[:120]
            if not title:
                return self._json({"ok": False})
            with LOCK:
                TASKS.append({"id": int(time.time() * 1000), "title": title,
                              "notes": str(d.get("notes", "")).strip()[:200],
                              "due": str(d.get("due", ""))[:10], "done": False,
                              "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "completed_at": ""})
                save_data()
            self._json({"ok": True})
        elif self.path == "/api/delete":
            with LOCK:
                TASKS[:] = [t for t in TASKS if t["id"] != d.get("id")]
                save_data()
            self._json({"ok": True})
        elif self.path == "/api/complete":
            with LOCK:
                task = next((t for t in TASKS if t["id"] == d.get("id") and not t["done"]), None)
                if task:
                    task["done"] = True
                    task["completed_at"] = datetime.now().strftime("%d %b %H:%M")
                    save_data()
            if not task:
                return self._json({"ok": False, "message": "Task not found."})
            if not CFG["call_on_complete"]:
                return self._json({"ok": True, "message": f"Completed: {task['title']}. Calling is turned off."})
            if not configured():
                return self._json({"ok": False, "message": "Task completed, but no call was made. Fill in the phone settings first."})
            threading.Thread(target=call_about_task, args=(dict(task),), daemon=True).start()
            self._json({"ok": True, "message": f"Completed: {task['title']}. Calling your phone now..."})
        elif self.path == "/api/settings":
            phone, frm = str(d.get("phone", "")).strip(), str(d.get("from", "")).strip()
            if phone and not PHONE_RE.match(phone):
                return self._json({"ok": False, "message": "Phone must include country code, like +919876543210."})
            if frm and not PHONE_RE.match(frm):
                return self._json({"ok": False, "message": "Twilio number must look like +14155551234."})
            with LOCK:
                CFG["phone"], CFG["from"] = phone, frm
                if d.get("sid"):
                    CFG["sid"] = str(d["sid"]).strip()
                if d.get("token"):
                    CFG["token"] = str(d["token"]).strip()
                CFG["call_on_complete"] = bool(d.get("call_on_complete", True))
                save_data()
            self._json({"ok": True, "message": "Settings saved." if configured()
                        else "Saved, but some call settings are still missing."})
        elif self.path == "/api/testcall":
            if not configured():
                return self._json({"ok": False, "message": "Fill in and save all four call settings first."})
            threading.Thread(target=call_about_task, args=({"id": 0, "title": "Test call"}, True), daemon=True).start()
            self._json({"ok": True, "message": "Test call started. Your phone should ring in a few seconds."})
        else:
            self._send(b"Not found", "text/plain", 404)

    def log_message(self, *args):
        pass


def main():
    load_data()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Task Call Agent running at {url}  (Ctrl+C to stop)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()