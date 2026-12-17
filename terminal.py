#!/usr/bin/env python3
"""
Flask web terminal: type a command in the browser, run it in this container,
see the output.

Configuration (environment variables):
    WEB_TERMINAL_TOKEN    Required auth token. If unset, a random one is
                          generated at startup and printed to stdout
                          (visible in `docker logs`).
    WEB_TERMINAL_CWD      Directory commands run in. Default: $HOME.
    WEB_TERMINAL_TIMEOUT  Per-command timeout in seconds. Default: 30.
    HOST / PORT           Bind address. Default: 127.0.0.1:8080 for a local
                          run; the Dockerfile's CMD overrides these via
                          gunicorn.

WARNING: this executes arbitrary shell commands with the privileges of the
process. Anyone who can reach the URL *and* holds the token gets command
execution. Keep it behind an auth gateway or a private network, and shut the
container down when you are done with it.
"""

import os
import secrets
import subprocess

from flask import Flask, abort, jsonify, render_template_string, request

TIMEOUT_SECONDS = int(os.environ.get("WEB_TERMINAL_TIMEOUT", "30"))

# Prefer an injected token so it survives restarts and multiple workers.
# Otherwise generate one per launch and print it to the logs.
TOKEN = os.environ.get("WEB_TERMINAL_TOKEN") or secrets.token_urlsafe(32)
_TOKEN_BYTES = TOKEN.encode("utf-8")


def _resolve_cwd() -> str:
    for candidate in (os.environ.get("WEB_TERMINAL_CWD"),
                      os.path.expanduser("~"),
                      os.getcwd()):
        if candidate and os.path.isdir(candidate):
            return candidate
    return "/"


WORK_DIR = _resolve_cwd()

app = Flask(__name__)

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="referrer" content="no-referrer">
<title>Web Terminal</title>
<style>
  body { background:#111; color:#ddd; font-family: Menlo, Monaco, monospace;
         max-width: 900px; margin: 40px auto; padding: 0 16px; }
  form { display:flex; gap:8px; }
  input { flex:1; padding:10px; background:#1c1c1c; color:#eee;
          border:1px solid #444; border-radius:4px; font:inherit; }
  button { padding:10px 20px; background:#2d6cdf; color:#fff; border:0;
           border-radius:4px; font:inherit; cursor:pointer; }
  button:disabled { opacity:.5; cursor:wait; }
  pre { background:#000; padding:14px; border-radius:4px; min-height:300px;
        white-space:pre-wrap; word-break:break-word; }
  .cmd { color:#6cf; } .err { color:#f77; } .meta { color:#888; }
  h2 small { color:#888; font-weight:normal; font-size:13px; }
</style>
</head>
<body>
<h2>Web Terminal <small>{{ workdir }}</small></h2>
<form id="f">
  <input id="cmd" placeholder="e.g. ls -la" autocomplete="off" autofocus>
  <button id="run" type="submit">Run</button>
</form>
<pre id="out"></pre>
<script>
const TOKEN = {{ token|tojson }};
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
      headers: {"Content-Type": "application/json", "X-Token": TOKEN},
      body: JSON.stringify({command})
    });
    const d = await r.json();
    if (d.stdout) add(d.stdout);
    if (d.stderr) add(d.stderr, "err");
    add("[exit code: " + d.returncode + "]\\n\\n", "meta");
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


def _authorized(supplied: str) -> bool:
    # compare_digest raises TypeError on non-ASCII str, so compare bytes.
    return secrets.compare_digest(supplied.encode("utf-8", "replace"),
                                  _TOKEN_BYTES)


@app.route("/healthz")
def healthz():
    """Unauthenticated liveness probe for the deploy platform."""
    return "ok", 200


@app.route("/")
def index():
    if not _authorized(request.args.get("token", "")):
        abort(403)
    return render_template_string(PAGE, token=TOKEN, workdir=WORK_DIR)


@app.route("/run", methods=["POST"])
def run():
    if not _authorized(request.headers.get("X-Token", "")):
        abort(403)

    data = request.get_json(silent=True) or {}
    command = (data.get("command") or "").strip()
    if not command:
        return jsonify(stdout="", stderr="No command given\n", returncode=1), 400

    try:
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT_SECONDS,
            cwd=WORK_DIR,
        )
        return jsonify(
            stdout=result.stdout,
            stderr=result.stderr,
            returncode=result.returncode,
        )
    except subprocess.TimeoutExpired:
        return jsonify(
            stdout="",
            stderr=f"Command timed out after {TIMEOUT_SECONDS}s\n",
            returncode=124,
        )


if not os.environ.get("WEB_TERMINAL_TOKEN"):
    print(f"[web_terminal] generated token: {TOKEN}", flush=True)
print(f"[web_terminal] commands run in: {WORK_DIR}", flush=True)

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    print(f"\n  Open: http://{host}:{port}/?token={TOKEN}\n", flush=True)
    app.run(host=host, port=port, debug=False)
