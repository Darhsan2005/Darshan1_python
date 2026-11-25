#!/usr/bin/env python3
"""
Storage Intelligence - local laptop storage dashboard.

Run:   python storage_dashboard.py
Then it opens http://127.0.0.1:8000 in your browser.

- Python 3.8+, standard library only (no pip install).
- Read-only: it never deletes or changes any file.
- Served on 127.0.0.1, so it is only reachable from your own laptop.
"""

import json
import os
import platform
import shutil
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST, PORT = "127.0.0.1", 8000


# ----------------------------------------------------------------------------
# Storage logic
# ----------------------------------------------------------------------------
def system_drive() -> str:
    if platform.system() == "Windows":
        return os.path.splitdrive(str(Path.home()))[0] + "\\"
    return "/"


def get_storage() -> dict:
    drive = system_drive()
    total, used, free = shutil.disk_usage(drive)
    return {
        "drive": drive,
        "os": f"{platform.system()} {platform.release()}",
        "total": total,
        "used": used,
        "free": free,
        "percent": round(used / total * 100, 1),
    }


def dir_size(path: str) -> int:
    total = 0
    for dirpath, _, files in os.walk(path, onerror=lambda e: None):
        for f in files:
            fp = os.path.join(dirpath, f)
            try:
                if not os.path.islink(fp):
                    total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def scan_home(limit: int = 10) -> list:
    """Size of each top-level item in the home folder, largest first."""
    home = Path.home()
    results = []
    try:
        entries = list(os.scandir(home))
    except OSError:
        return results
    for e in entries:
        try:
            if e.is_symlink():
                continue
            size = dir_size(e.path) if e.is_dir(follow_symlinks=False) else e.stat().st_size
            results.append({"name": e.name, "bytes": size, "is_dir": e.is_dir(follow_symlinks=False)})
        except OSError:
            continue
    results.sort(key=lambda r: r["bytes"], reverse=True)
    return results[:limit]


# ----------------------------------------------------------------------------
# Web page (single file, no external libraries; chart is drawn on a canvas)
# ----------------------------------------------------------------------------
PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Storage Intelligence</title>
<style>
  :root {
    --bg1:#14213d; --bg2:#070b16; --card:#111827; --border:#26324a;
    --text:#f1f5f9; --muted:#94a3b8;
    --blue:#60a5fa; --purple:#a066ff; --teal:#34d3bd;
    --green:#34d399; --amber:#fbbf24; --red:#f87171;
  }
  * { box-sizing: border-box; }
  body {
    margin:0; min-height:100vh; color:var(--text);
    font-family: "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif;
    background: linear-gradient(135deg, var(--bg1) 0%, var(--bg2) 60%);
    background-attachment: fixed;
  }
  .wrap { max-width:1150px; margin:0 auto; padding:32px 24px 48px; }
  h1 { margin:0; font-size:32px; display:flex; align-items:center; gap:12px; }
  .sub { color:var(--muted); margin:14px 0 28px; }
  .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:20px; }
  .card {
    background:rgba(17,24,39,.85); border:1px solid var(--border);
    border-radius:22px; padding:24px;
  }
  .card .label { color:var(--muted); font-size:15px; }
  .card .value { font-size:34px; font-weight:700; margin-top:14px; }
  .blue{color:var(--blue)} .purple{color:var(--purple)} .teal{color:var(--teal)}
  .status { margin-top:8px; font-size:16px; display:flex; align-items:center; gap:8px; }
  .dot { width:9px; height:9px; border-radius:50%; background:var(--green); }
  .grid { display:grid; grid-template-columns:1.1fr 1fr; gap:20px; margin-top:24px; }
  .card h2 { margin:0 0 18px; font-size:19px; display:flex; align-items:center; gap:10px; }
  .chartbox { display:flex; flex-direction:column; align-items:center; }
  .legend { display:flex; gap:18px; font-size:14px; margin-bottom:12px; }
  .legend span::before {
    content:""; display:inline-block; width:34px; height:12px;
    margin-right:6px; vertical-align:middle; border-radius:2px;
  }
  .legend .u::before { background:var(--purple); }
  .legend .f::before { background:var(--teal); }
  canvas { max-width:100%; }
  .msg {
    background:#12203b; border-radius:14px; padding:18px 20px; line-height:1.5;
  }
  .msg.warn { background:#3a2f12; } .msg.crit { background:#3b1717; }
  button {
    margin-top:20px; margin-right:10px; border:0; cursor:pointer; color:#fff;
    padding:13px 20px; border-radius:11px; font-size:15px; font-weight:600;
    background:linear-gradient(90deg,#4f7cff,#a066ff);
  }
  button.alt { background:#1f2a44; }
  button:disabled { opacity:.6; cursor:wait; }
  ul.folders { list-style:none; padding:0; margin:22px 0 0; }
  ul.folders li { margin-bottom:12px; font-size:14px; }
  .row { display:flex; justify-content:space-between; margin-bottom:5px; }
  .track { height:8px; background:#1f2a44; border-radius:6px; overflow:hidden; }
  .fill { height:100%; background:linear-gradient(90deg,#4f7cff,#a066ff); }
  .foot { color:var(--muted); font-size:13px; margin-top:22px; }
  @media (max-width:900px){ .stats{grid-template-columns:repeat(2,1fr)} .grid{grid-template-columns:1fr} }
</style>
</head>
<body>
<div class="wrap">
  <h1><span>&#128190;</span> Storage Intelligence</h1>
  <div class="sub">AI-powered style computer storage monitor</div>

  <div class="stats">
    <div class="card"><div class="label">Total Storage</div><div class="value blue" id="total">--</div></div>
    <div class="card"><div class="label">Used Storage</div><div class="value purple" id="used">--</div></div>
    <div class="card"><div class="label">Free Storage</div><div class="value teal" id="free">--</div></div>
    <div class="card">
      <div class="label">Storage Usage</div>
      <div class="value" id="pct">--</div>
      <div class="status"><span class="dot" id="dot"></span><span id="state">--</span></div>
    </div>
  </div>

  <div class="grid">
    <div class="card chartbox">
      <h2 style="align-self:flex-start">Storage Usage Chart</h2>
      <div class="legend"><span class="u">Used</span><span class="f">Free</span></div>
      <canvas id="chart" width="360" height="360"></canvas>
    </div>

    <div class="card">
      <h2><span>&#129302;</span> Smart Storage Analysis</h2>
      <div class="msg" id="msg">Loading...</div>
      <button id="refresh">&#8635; Refresh Storage</button>
      <button id="scan" class="alt">&#128193; Scan Folders</button>
      <ul class="folders" id="folders"></ul>
      <div class="foot" id="foot"></div>
    </div>
  </div>
</div>

<script>
const GB = 1024 ** 3;
const fmtGB = b => (b / GB).toFixed(2) + " GB";
const fmt = b => b >= GB ? (b / GB).toFixed(1) + " GB"
               : b >= 1048576 ? (b / 1048576).toFixed(0) + " MB"
               : (b / 1024).toFixed(0) + " KB";
const $ = id => document.getElementById(id);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

function drawDonut(pct) {
  const c = $("chart"), ctx = c.getContext("2d");
  const dpr = window.devicePixelRatio || 1, size = 360;
  c.width = size * dpr; c.height = size * dpr;
  c.style.width = size + "px"; c.style.height = size + "px";
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, size, size);
  const cx = size / 2, cy = size / 2, outer = 165, inner = 105;
  const start = -Math.PI / 2, usedEnd = start + (pct / 100) * Math.PI * 2;
  const seg = (a, b, color) => {
    ctx.beginPath();
    ctx.arc(cx, cy, outer, a, b);
    ctx.arc(cx, cy, inner, b, a, true);
    ctx.closePath();
    ctx.fillStyle = color; ctx.fill();
  };
  seg(start, usedEnd, css("--purple"));
  seg(usedEnd, start + Math.PI * 2, css("--teal"));
  ctx.fillStyle = css("--text");
  ctx.font = "700 34px Segoe UI, Arial"; ctx.textAlign = "center";
  ctx.fillText(pct.toFixed(1) + "%", cx, cy + 6);
  ctx.fillStyle = css("--muted"); ctx.font = "14px Segoe UI, Arial";
  ctx.fillText("used", cx, cy + 30);
}

function analysis(d) {
  const freePct = 100 - d.percent;
  if (d.percent >= 85)
    return ["crit", "#f87171", "Critical",
      `Storage is almost full (${d.percent}% used, only ${fmtGB(d.free)} free). ` +
      "Delete or archive large files now; low free space slows the laptop and can break updates."];
  if (d.percent >= 70)
    return ["warn", "#fbbf24", "Warning",
      `Storage is getting tight (${d.percent}% used, ${fmtGB(d.free)} free). ` +
      "Use Scan Folders to find big items you can archive or remove."];
  return ["", "#34d399", "Healthy",
    `Storage is healthy. You have enough free space (${freePct.toFixed(1)}% free, ${fmtGB(d.free)}).`];
}

function render(d) {
  $("total").textContent = fmtGB(d.total);
  $("used").textContent = fmtGB(d.used);
  $("free").textContent = fmtGB(d.free);
  $("pct").textContent = d.percent + "%";
  const [cls, color, label, text] = analysis(d);
  $("state").textContent = label;
  $("dot").style.background = color;
  $("msg").className = "msg " + cls;
  $("msg").textContent = text;
  $("foot").textContent = `Drive ${d.drive} on ${d.os} - updated ${new Date().toLocaleTimeString()}`;
  drawDonut(d.percent);
}

async function loadStorage() {
  const btn = $("refresh"); btn.disabled = true;
  try {
    const r = await fetch("/api/storage");
    render(await r.json());
  } catch (e) {
    $("msg").textContent = "Could not read storage. Is the Python script still running?";
  }
  btn.disabled = false;
}

async function scanFolders() {
  const btn = $("scan"), list = $("folders");
  btn.disabled = true; list.innerHTML = "<li>Scanning your home folder, please wait...</li>";
  try {
    const r = await fetch("/api/scan");
    const data = await r.json();
    const max = data.folders.length ? data.folders[0].bytes : 1;
    list.innerHTML = "";
    data.folders.forEach(f => {
      const li = document.createElement("li");
      const row = document.createElement("div"); row.className = "row";
      const n = document.createElement("span"); n.textContent = (f.is_dir ? "\uD83D\uDCC1 " : "\uD83D\uDCC4 ") + f.name;
      const s = document.createElement("span"); s.textContent = fmt(f.bytes);
      row.append(n, s);
      const track = document.createElement("div"); track.className = "track";
      const fill = document.createElement("div"); fill.className = "fill";
      fill.style.width = Math.max(2, f.bytes / max * 100) + "%";
      track.append(fill); li.append(row, track); list.append(li);
    });
  } catch (e) {
    list.innerHTML = "<li>Scan failed.</li>";
  }
  btn.disabled = false;
}

$("refresh").addEventListener("click", loadStorage);
$("scan").addEventListener("click", scanFolders);
loadStorage();
setInterval(loadStorage, 60000);   // auto-refresh every minute
</script>
</body>
</html>
"""


# ----------------------------------------------------------------------------
# Tiny HTTP server
# ----------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif self.path == "/api/storage":
            self._send(json.dumps(get_storage()).encode(), "application/json")
        elif self.path == "/api/scan":
            self._send(json.dumps({"folders": scan_home()}).encode(), "application/json")
        else:
            self._send(b"Not found", "text/plain", 404)

    def log_message(self, *args):  # keep the terminal quiet
        pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"Storage Intelligence running at {url}  (Ctrl+C to stop)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()