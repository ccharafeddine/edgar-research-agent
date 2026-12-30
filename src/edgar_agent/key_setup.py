"""Masked local setup helpers for saving ANTHROPIC_API_KEY into .env safely."""

from __future__ import annotations

import getpass
import html
import secrets
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def save_anthropic_api_key(api_key: str, env_path: Path | str) -> Path:
    """Create or update ANTHROPIC_API_KEY in a .env file without touching other lines.

    Never logs or returns the key value.
    """
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("API key cannot be empty.")
    if any(ch in cleaned for ch in ("\r", "\n")):
        raise ValueError("API key must be a single line.")

    path = Path(env_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    existing_lines: list[str] = []
    if path.exists():
        existing_lines = path.read_text(encoding="utf-8").splitlines()

    new_lines: list[str] = []
    replaced = False
    for line in existing_lines:
        stripped = line.lstrip()
        if stripped.startswith("ANTHROPIC_API_KEY="):
            if not replaced:
                new_lines.append(f"ANTHROPIC_API_KEY={cleaned}")
                replaced = True
        else:
            new_lines.append(line)

    if not replaced:
        new_lines.append(f"ANTHROPIC_API_KEY={cleaned}")

    path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return path


def _build_form_html(csrf_token: str, env_display: str, error_msg: str = "") -> str:
    err_block = f'<p class="error">{html.escape(error_msg)}</p>' if error_msg else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>EDGAR Research Agent — API Key Setup</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #e2e8f0; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 28px 32px; width: 420px; box-shadow: 0 10px 30px rgba(0,0,0,0.35); }}
  h1 {{ font-size: 1.25rem; margin: 0 0 8px 0; color: #f8fafc; }}
  p {{ font-size: 0.9rem; color: #94a3b8; line-height: 1.45; margin: 0 0 18px 0; }}
  label {{ display: block; font-size: 0.85rem; font-weight: 600; margin-bottom: 6px; color: #cbd5e1; }}
  input[type="password"] {{ width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: 0.95rem; }}
  button {{ margin-top: 14px; width: 100%; padding: 10px 14px; border: none; border-radius: 8px; background: #3b82f6; color: #fff; font-weight: 600; font-size: 0.95rem; cursor: pointer; }}
  button:hover {{ background: #2563eb; }}
  .note {{ margin-top: 14px; font-size: 0.78rem; color: #64748b; }}
  .error {{ color: #f87171; font-size: 0.85rem; margin-bottom: 12px; }}
  code {{ color: #93c5fd; }}
</style>
</head>
<body>
  <div class="card">
    <h1>EDGAR Research Agent — API Key Setup</h1>
    <p>Paste your Anthropic API key below. It is saved locally into <code>{html.escape(env_display)}</code> (gitignored) and never printed or sent anywhere else.</p>
    {err_block}
    <form method="POST" action="/save" autocomplete="off">
      <input type="hidden" name="csrf_token" value="{html.escape(csrf_token)}" />
      <label for="api_key">Anthropic API Key</label>
      <input id="api_key" name="api_key" type="password" placeholder="sk-ant-..." required autofocus />
      <button type="submit">Save to .env</button>
    </form>
    <p class="note">Bound strictly to 127.0.0.1. This local server exits automatically right after saving.</p>
  </div>
</body>
</html>"""


def _build_saved_html(env_display: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Saved — EDGAR Research Agent</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #e2e8f0; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; }}
  .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 28px 32px; width: 420px; text-align: center; box-shadow: 0 10px 30px rgba(0,0,0,0.35); }}
  h1 {{ font-size: 1.3rem; margin: 0 0 10px 0; color: #4ade80; }}
  p {{ font-size: 0.92rem; color: #cbd5e1; line-height: 1.5; }}
  code {{ color: #93c5fd; }}
</style>
</head>
<body>
  <div class="card">
    <h1>Saved! You can close this tab.</h1>
    <p><code>ANTHROPIC_API_KEY</code> has been written to <code>{html.escape(env_display)}</code>. The local setup server has shut down.</p>
  </div>
</body>
</html>"""


def run_setup_web(env_path: Path | str, port: int = 8765, open_browser: bool = True) -> Path:
    """Launch a localhost-only masked form to save ANTHROPIC_API_KEY into .env."""
    target_path = Path(env_path)
    csrf_token = secrets.token_urlsafe(24)
    saved_flag = {"done": False}

    class SetupHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_html(self, status: int, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            if self.path not in ("/", "/index.html"):
                self._send_html(404, "Not Found")
                return
            self._send_html(200, _build_form_html(csrf_token, target_path.name))

        def do_POST(self) -> None:
            if self.path != "/save":
                self._send_html(404, "Not Found")
                return
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw_body = self.rfile.read(min(length, 65536)).decode("utf-8", errors="replace")
            fields = urllib.parse.parse_qs(raw_body)
            token = (fields.get("csrf_token") or [""])[0]
            if not secrets.compare_digest(token, csrf_token):
                self._send_html(403, _build_form_html(csrf_token, target_path.name, "Invalid session token. Please refresh."))
                return

            api_key = (fields.get("api_key") or [""])[0]
            try:
                save_anthropic_api_key(api_key, target_path)
            except ValueError as exc:
                self._send_html(400, _build_form_html(csrf_token, target_path.name, str(exc)))
                return

            saved_flag["done"] = True
            self._send_html(200, _build_saved_html(target_path.name))
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    try:
        server = HTTPServer(("127.0.0.1", port), SetupHandler)
    except OSError:
        server = HTTPServer(("127.0.0.1", 0), SetupHandler)

    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    print(f"Local API key setup form running at {url}")
    print(f"Saving to: {target_path}")
    print("Waiting for form submission (press Ctrl+C to cancel)...")

    if open_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nCancelled.")
    finally:
        server.server_close()

    if saved_flag["done"]:
        print(f"Saved ANTHROPIC_API_KEY to {target_path} (key value not displayed).")
    return target_path


def run_setup_cli(env_path: Path | str) -> Path:
    """Interactive masked CLI prompt using getpass to save ANTHROPIC_API_KEY into .env."""
    target_path = Path(env_path)
    print(f"This will save ANTHROPIC_API_KEY into {target_path} (gitignored).")
    api_key = getpass.getpass("Paste your Anthropic API key (input hidden): ")
    save_anthropic_api_key(api_key, target_path)
    print(f"Saved ANTHROPIC_API_KEY to {target_path} (key value not displayed).")
    return target_path
