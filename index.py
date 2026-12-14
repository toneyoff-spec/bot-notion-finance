"""Application WSGI (Vercel) : /api/webhook recoit Telegram, /api/setup branche le webhook."""
import json

import botlib


def _resp(start_response, code, body):
    raw = json.dumps(body).encode()
    start_response(f"{code} OK" if code == 200 else f"{code} ERR", [("content-type", "application/json"), ("content-length", str(len(raw)))])
    return [raw]


def app(environ, start_response):
    path = environ.get("PATH_INFO", "")
    method = environ.get("REQUEST_METHOD", "GET")
    host = environ.get("HTTP_X_FORWARDED_HOST") or environ.get("HTTP_HOST", "")

    if path.rstrip("/") == "/api/setup":
        if not botlib.TOKEN:
            return _resp(start_response, 500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"})
        try:
            body = botlib.tg("setWebhook", {"url": f"https://{host}/api/webhook", "secret_token": botlib.webhook_secret(),
                                             "allowed_updates": ["message", "edited_message", "callback_query"]})
            botlib.tg("setMyCommands", {"commands": [
                {"command": "creatrice", "description": "Changer de créatrice"},
                {"command": "bilan", "description": "Bilan du mois"},
                {"command": "annuler", "description": "Annuler la dernière"},
                {"command": "aide", "description": "Aide"}]})
            return _resp(start_response, 200, body)
        except Exception as e:
            return _resp(start_response, 500, {"ok": False, "error": repr(e)})

    if path.rstrip("/") == "/api/me":
        try:
            me = botlib.tg("getMe", {}).get("result", {})
            return _resp(start_response, 200, {"username": me.get("username"), "name": me.get("first_name")})
        except Exception as e:
            return _resp(start_response, 500, {"ok": False, "error": repr(e)})

    if path.rstrip("/") == "/api/info":
        try:
            w = botlib.tg("getWebhookInfo", {}).get("result", {})
            return _resp(start_response, 200, {"allowed_updates": w.get("allowed_updates"), "pending": w.get("pending_update_count"), "last_error": w.get("last_error_message")})
        except Exception as e:
            return _resp(start_response, 500, {"ok": False, "error": repr(e)})

    if path.rstrip("/") == "/api/webhook" and method == "POST":
        if not botlib.TOKEN:
            return _resp(start_response, 500, {"ok": False, "error": "TELEGRAM_BOT_TOKEN manquant"})
        if environ.get("HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN") != botlib.webhook_secret():
            return _resp(start_response, 403, {"ok": False})
        try:
            n = int(environ.get("CONTENT_LENGTH") or 0)
            botlib.handle(json.loads(environ["wsgi.input"].read(n) or b"{}"))
        except Exception as e:  # toujours 200 : Telegram ne doit pas rejouer l'update
            print("[webhook] erreur:", repr(e))
        return _resp(start_response, 200, {"ok": True})

    return _resp(start_response, 200, {"ok": True, "token": bool(botlib.TOKEN),
                                       "ingest": bool(botlib.INGEST_URL and botlib.INGEST_KEY), "admins": len(botlib.ADMIN_IDS)})
