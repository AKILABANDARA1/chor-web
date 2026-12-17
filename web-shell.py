#!/usr/bin/env python3
"""Minimal web terminal: type a shell command, see its output."""

import subprocess

from flask import Flask, jsonify, render_template_string, request

app = Flask(__name__)
TIMEOUT = 30

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Web Terminal</title>
<style>
  body { background:#111; color:#ddd; font-family:Menlo,Monaco,monospace;
         max-width:900px; margin:40px auto; padding:0 16px; }
  form { display:flex; gap:8px; }
  input { flex:1; padding:10px; background:#1c1c1c; color:#eee;
          border:1px solid #444; border-radius:4px; font:inherit; }
  button { padding:10px 20px; background:#2d6cdf; color:#fff; border:0;
           border-radius:4px; font:inherit; cursor:pointer; }
  button:disabled { opacity:.5; }
  pre { background:#000; padding:14px; border-radius:4px; min-height:300px;
        white-space:pre-wrap; word-break:break-word; }
  .cmd { color:#6cf; } .err { color:#f77; } .meta { color:#888; }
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

function add(text, cls) {
  const s = document.createElement("span");
  if (cls) s.className = cls;
  s.textContent = text;
  out.appendChild(s);
  out.scrollTop = out.scrollHeight;
}

document.getElementById("f").addEventListener("submit", async (e) => {
  e.preventDefault();
  const command = cmd.value.trim();
  if (!command) return;
  btn.disabled = true;
  add("$ " + command + "\\n", "cmd");
  try {
    const r = await fetch("run", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({command})
    });
    const d = await r.json();
    if (d.stdout) add(d.stdout);
    if (d.stderr) add(d.stderr, "err");
    add("[exit " + d.returncode + "]\\n\\n", "meta");
  } catch (err) {
    add("Request failed: " + err + "\\n\\n", "err");
  }
  btn.disabled = false;
  cmd.value = "";
  cmd.focus();
});
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(PAGE)


@app.route("/run", methods=["POST"])
def run():
    command = ((request.get_json(silent=True) or {}).get("command") or "").strip()
    if not command:
        return jsonify(stdout="", stderr="No command given\n", returncode=1)
    try:
        r = subprocess.run(command, shell=True, capture_output=True,
                           text=True, errors="replace", timeout=TIMEOUT)
        return jsonify(stdout=r.stdout, stderr=r.stderr, returncode=r.returncode)
    except subprocess.TimeoutExpired:
        return jsonify(stdout="", stderr=f"Timed out after {TIMEOUT}s\n",
                       returncode=124)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
