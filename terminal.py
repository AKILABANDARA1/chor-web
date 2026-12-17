#!/usr/bin/env python3
"""Web terminal with live streaming output."""

import json
import os
import selectors
import signal
import subprocess
import time

from flask import Flask, Response, render_template_string, request

app = Flask(__name__)
TIMEOUT = 30

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Web Terminal</title>
<style>
  body { background:#111; color:#ddd; font-family:Menlo,Monaco,monospace;
         max-width:980px; margin:40px auto; padding:0 16px; }
  form { display:flex; gap:8px; }
  input { flex:1; padding:10px; background:#1c1c1c; color:#eee;
          border:1px solid #444; border-radius:4px; font:inherit; }
  button { padding:10px 20px; background:#2d6cdf; color:#fff; border:0;
           border-radius:4px; font:inherit; cursor:pointer; }
  button.stop { background:#a33; }
  pre { background:#000; padding:14px; border-radius:4px; min-height:340px;
        max-height:65vh; overflow-y:auto; white-space:pre-wrap;
        word-break:break-word; }
  .cmd { color:#6cf; } .err { color:#f77; } .meta { color:#888; }
  .ok { color:#7c7; } .bad { color:#f77; }
</style>
</head>
<body>
<h2>Web Terminal</h2>
<form id="f">
  <input id="cmd" placeholder="e.g. ls -la" autocomplete="off" autofocus>
  <button id="run" type="submit">Run</button>
</form>
<pre id="out"></pre>
<script>
const out = document.getElementById("out");
const cmd = document.getElementById("cmd");
const btn = document.getElementById("run");
let controller = null;

function add(text, cls) {
  const atBottom = out.scrollHeight - out.scrollTop - out.clientHeight < 40;
  const s = document.createElement("span");
  if (cls) s.className = cls;
  s.textContent = text;
  out.appendChild(s);
  if (atBottom) out.scrollTop = out.scrollHeight;
}

function stamp() {
  return new Date().toLocaleTimeString([], {hour12:false});
}

document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();

  if (controller) { controller.abort(); return; }

  const command = cmd.value.trim();
  if (!command) return;
  cmd.value = "";

  add("[" + stamp() + "] $ " + command + "\\n", "cmd");
  btn.textContent = "Stop";
  btn.classList.add("stop");
  controller = new AbortController();

  try {
    const r = await fetch("run", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({command}),
      signal: controller.signal
    });
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      buf += dec.decode(value, {stream:true});
      let i;
      while ((i = buf.indexOf("\\n")) >= 0) {
        const line = buf.slice(0, i); buf = buf.slice(i + 1);
        if (!line) continue;
        const m = JSON.parse(line);
        if (m.s === "out") add(m.d);
        else if (m.s === "err") add(m.d, "err");
        else if (m.s === "end") {
          let tail = "[exit " + m.code;
          if (m.signal) tail += " — killed by " + m.signal;
          tail += " · " + m.secs + "s]";
          add(tail + "\\n\\n", m.code === 0 ? "ok" : "bad");
        }
      }
    }
  } catch (err) {
    if (err.name === "AbortError") add("[aborted by user]\\n\\n", "meta");
    else add("Request failed: " + err + "\\n\\n", "err");
  }

  controller = null;
  btn.textContent = "Run";
  btn.classList.remove("stop");
  cmd.focus();
});
</script>
</body>
</html>
"""


def ndjson(**kw):
    return json.dumps(kw) + "\n"


def stream(command):
    started = time.monotonic()
    # start_new_session so the whole process group can be killed on timeout —
    # shell=True means children would otherwise survive.
    p = subprocess.Popen(command, shell=True, start_new_session=True,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    sel = selectors.DefaultSelector()
    sel.register(p.stdout, selectors.EVENT_READ, "out")
    sel.register(p.stderr, selectors.EVENT_READ, "err")
    live = 2
    timed_out = False

    try:
        while live:
            left = TIMEOUT - (time.monotonic() - started)
            if left <= 0:
                timed_out = True
                break
            for key, _ in sel.select(timeout=min(0.2, left)):
                chunk = key.fileobj.read1(8192)
                if not chunk:
                    sel.unregister(key.fileobj)
                    live -= 1
                    continue
                yield ndjson(s=key.data, d=chunk.decode("utf-8", "replace"))

        if not timed_out:
            left = TIMEOUT - (time.monotonic() - started)
            try:
                p.wait(timeout=max(0.0, left))
            except subprocess.TimeoutExpired:
                timed_out = True
    finally:
        sel.close()

    if timed_out:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.wait()
        yield ndjson(s="err", d=f"\nTimed out after {TIMEOUT}s — "
                                f"process group killed\n")

    rc = p.returncode
    signame = None
    if rc is not None and rc < 0:
        try:
            signame = signal.Signals(-rc).name
        except ValueError:
            signame = f"signal {-rc}"

    yield ndjson(s="end", code=rc, signal=signame,
                 secs=round(time.monotonic() - started, 2))


@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/run", methods=["POST"])
def run():
    command = ((request.get_json(silent=True) or {}).get("command") or "").strip()
    if not command:
        return Response(ndjson(s="err", d="No command given\n")
                        + ndjson(s="end", code=1, signal=None, secs=0.0),
                        mimetype="application/x-ndjson")
    return Response(
        stream(command),
        mimetype="application/x-ndjson",
        # Stops nginx/openresty in front of the container from buffering the
        # whole response, which would defeat streaming.
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
