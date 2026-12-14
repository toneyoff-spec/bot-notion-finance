import json
from http.server import BaseHTTPRequestHandler

from _common import TOKEN, process_update, webhook_secret


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200, {"ok": True, "bot": bool(TOKEN)})

    def do_POST(self):
        if not TOKEN:
            return self._send(500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"})
        if self.headers.get("x-telegram-bot-api-secret-token") != webhook_secret():
            return self._send(403, {"ok": False})
        try:
            length = int(self.headers.get("content-length", "0"))
            data = json.loads(self.rfile.read(length) or b"{}")
            process_update(data)
        except Exception as e:  # toujours repondre 200 : Telegram ne doit pas rejouer l'update
            print(f"[webhook] erreur: {e!r}")
        self._send(200, {"ok": True})
