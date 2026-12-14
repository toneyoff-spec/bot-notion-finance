import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(__file__))
import _lib  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200, {"ok": True, "token": bool(_lib.TOKEN), "ingest": bool(_lib.INGEST_URL and _lib.INGEST_KEY), "admins": len(_lib.ADMIN_IDS)})

    def do_POST(self):
        if not _lib.TOKEN:
            return self._send(500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"})
        if self.headers.get("x-telegram-bot-api-secret-token") != _lib.webhook_secret():
            return self._send(403, {"ok": False})
        try:
            n = int(self.headers.get("content-length", "0"))
            _lib.handle(json.loads(self.rfile.read(n) or b"{}"))
        except Exception as e:  # toujours 200 : Telegram ne doit pas rejouer l'update
            print("[webhook] erreur:", repr(e))
        self._send(200, {"ok": True})
