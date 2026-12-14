import asyncio
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PERSIST_FILE = "/tmp/bot_persistence.pickle"
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")


def webhook_secret() -> str:
    """Secret du webhook derive du jeton du bot (rien de plus a configurer)."""
    return hashlib.sha256(("wh:" + TOKEN).encode()).hexdigest()[:40]


def _restore_persistence():
    import settings
    if not settings._store_cfg()[0]:
        return  # pas de stockage distant : on garde le fichier local tel quel
    try:
        raw = settings.store_get("persistence")
    except Exception:
        raw = None
    if os.path.exists(PERSIST_FILE):
        os.remove(PERSIST_FILE)
    if raw:
        with open(PERSIST_FILE, "wb") as f:
            f.write(base64.b64decode(raw))


def _save_persistence():
    import settings
    if os.path.exists(PERSIST_FILE):
        with open(PERSIST_FILE, "rb") as f:
            settings.store_put("persistence", base64.b64encode(f.read()).decode())


async def _process(data: dict):
    from telegram import Update
    from telegram.ext import PicklePersistence
    import bot
    import settings

    settings.reset_cache()
    _restore_persistence()
    persistence = PicklePersistence(filepath=PERSIST_FILE)
    application = bot.build_application(persistence)
    await application.initialize()
    try:
        update = Update.de_json(data, application.bot)
        await application.process_update(update)
    finally:
        await application.shutdown()
    _save_persistence()


def process_update(data: dict):
    asyncio.run(_process(data))
