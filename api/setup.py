import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import _lib  # noqa: E402


class handler(BaseHTTPRequestHandler):
    """Ouvrir /api/setup une fois : branche Telegram sur ce deploiement."""

    def do_GET(self):
        if not _lib.TOKEN:
            body, code = {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"}, 500
        else:
            host = self.headers.get("x-forwarded-host") or self.headers.get("host")
            try:
                body = _lib.tg("setWebhook", {"url": f"https://{host}/api/webhook", "secret_token": _lib.webhook_secret(),
                                               "allowed_updates": ["message", "edited_message"]})
                code = 200
            except Exception as e:
                body, code = {"ok": False, "error": repr(e)}, 500
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
