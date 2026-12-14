import json
from http.server import BaseHTTPRequestHandler

import httpx

from _common import TOKEN, webhook_secret


class handler(BaseHTTPRequestHandler):
    """Ouvrir /api/setup une fois : branche Telegram sur ce deploiement (setWebhook)."""

    def do_GET(self):
        if not TOKEN:
            body, code = {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"}, 500
        else:
            host = self.headers.get("x-forwarded-host") or self.headers.get("host")
            r = httpx.post(
                f"https://api.telegram.org/bot{TOKEN}/setWebhook",
                json={
                    "url": f"https://{host}/api/webhook",
                    "secret_token": webhook_secret(),
                    "allowed_updates": ["message", "edited_message", "callback_query"],
                    "drop_pending_updates": False,
                },
                timeout=20.0,
            )
            body, code = r.json(), 200
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
