import json
import os

SETTINGS_FILE = os.path.join(os.path.dirname(__file__), "settings.json")

# Structure par defaut
DEFAULT_SETTINGS = {
    "topic_to_database": {},
    "databases": {},
    "admins": [],
}

# Admin IDs depuis variable d'environnement (separes par virgule)
# Exemple: ADMIN_IDS=123456789,987654321
ENV_ADMIN_IDS = os.getenv("ADMIN_IDS", "")


def get_admin_ids() -> list:
    """Retourne la liste des admin IDs."""
    settings = load_settings()
    admins = settings.get("admins", [])

    # Ajouter les admins depuis l'env
    if ENV_ADMIN_IDS:
        for admin_id in ENV_ADMIN_IDS.split(","):
            try:
                aid = int(admin_id.strip())
                if aid not in admins:
                    admins.append(aid)
            except ValueError:
                pass

    return admins


def add_admin(user_id: int):
    """Ajoute un admin."""
    settings = load_settings()
    if "admins" not in settings:
        settings["admins"] = []
    if user_id not in settings["admins"]:
        settings["admins"].append(user_id)
        save_settings(settings)


def remove_admin(user_id: int):
    """Supprime un admin."""
    settings = load_settings()
    if user_id in settings.get("admins", []):
        settings["admins"].remove(user_id)
        save_settings(settings)


def get_notion_api_key(chat_id: int = None) -> str:
    """Retourne l'API key Notion (chat > settings > env)."""
    settings = load_settings()
    # D'abord chercher dans la config du chat
    if chat_id:
        chat_config = settings.get("chats", {}).get(str(chat_id), {})
        if chat_config.get("notion_api_key"):
            return chat_config["notion_api_key"]
    # Sinon config globale
    return settings.get("notion_api_key") or os.getenv("NOTION_API_KEY", "")


def set_notion_api_key(api_key: str, chat_id: int = None):
    """Definit l'API key Notion (globale ou par chat)."""
    settings = load_settings()
    if chat_id:
        if "chats" not in settings:
            settings["chats"] = {}
        if str(chat_id) not in settings["chats"]:
            settings["chats"][str(chat_id)] = {}
        settings["chats"][str(chat_id)]["notion_api_key"] = api_key
    else:
        settings["notion_api_key"] = api_key
    save_settings(settings)


def get_db_for_type(db_type: str, chat_id: int = None) -> str | None:
    """Retourne le nom de la database pour un type (expenses/incomes) et un chat."""
    settings = load_settings()
    if chat_id:
        # Config par groupe
        chat_config = settings.get("chats", {}).get(str(chat_id), {})
        return chat_config.get("db_mapping", {}).get(db_type)
    # Fallback global (ancien format)
    return settings.get("db_mapping", {}).get(db_type)


def set_db_for_type(db_type: str, db_name: str, chat_id: int = None):
    """Associe un type (expenses/incomes) a une database pour un chat."""
    settings = load_settings()
    if chat_id:
        if "chats" not in settings:
            settings["chats"] = {}
        if str(chat_id) not in settings["chats"]:
            settings["chats"][str(chat_id)] = {"db_mapping": {}}
        if "db_mapping" not in settings["chats"][str(chat_id)]:
            settings["chats"][str(chat_id)]["db_mapping"] = {}
        settings["chats"][str(chat_id)]["db_mapping"][db_type] = db_name
    else:
        if "db_mapping" not in settings:
            settings["db_mapping"] = {}
        settings["db_mapping"][db_type] = db_name
    save_settings(settings)


def get_chat_config(chat_id: int) -> dict:
    """Retourne la config d'un chat."""
    settings = load_settings()
    return settings.get("chats", {}).get(str(chat_id), {})


def set_chat_name(chat_id: int, name: str):
    """Definit un nom pour un chat (pour faciliter l'identification)."""
    settings = load_settings()
    if "chats" not in settings:
        settings["chats"] = {}
    if str(chat_id) not in settings["chats"]:
        settings["chats"][str(chat_id)] = {}
    settings["chats"][str(chat_id)]["name"] = name
    save_settings(settings)


def list_chats() -> dict:
    """Liste tous les chats configures."""
    settings = load_settings()
    return settings.get("chats", {})


_CACHE = None


def _store_cfg():
    url = os.getenv("BOT_STORE_URL") or os.getenv("FIN_INGEST_URL", "").replace("/fin-ingest", "/bot-store")
    key = os.getenv("FIN_INGEST_KEY")
    return (url, key) if url and key else (None, None)


def store_get(name: str):
    """Lit une valeur (texte) dans le stockage distant. None si absente ou stockage non configure."""
    url, key = _store_cfg()
    if not url:
        return None
    import httpx
    r = httpx.post(url, json={"op": "get", "key": name}, headers={"x-ingest-key": key}, timeout=15.0)
    r.raise_for_status()
    return r.json().get("value")


def store_put(name: str, value: str):
    url, key = _store_cfg()
    if not url:
        return
    import httpx
    r = httpx.post(url, json={"op": "put", "key": name, "value": value}, headers={"x-ingest-key": key}, timeout=15.0)
    r.raise_for_status()


def reset_cache():
    """A appeler au debut de chaque requete (Vercel) pour relire les reglages."""
    global _CACHE
    _CACHE = None


def load_settings():
    """Charge les reglages : stockage distant si configure (Vercel), sinon fichier JSON local."""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    url, _ = _store_cfg()
    if url:
        try:
            raw = store_get("settings")
            data = json.loads(raw) if raw else {}
        except Exception:
            data = {}
        for k, v in DEFAULT_SETTINGS.items():
            data.setdefault(k, json.loads(json.dumps(v)))
        _CACHE = data
        return _CACHE
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return json.loads(json.dumps(DEFAULT_SETTINGS))
    return json.loads(json.dumps(DEFAULT_SETTINGS))


def save_settings(settings):
    """Sauvegarde les reglages (stockage distant si configure, sinon fichier JSON)."""
    global _CACHE
    url, _ = _store_cfg()
    if url:
        _CACHE = settings
        store_put("settings", json.dumps(settings))
        return
    with open(SETTINGS_FILE, "w") as f:
        json.dump(settings, f, indent=2)


def get_topic_mapping():
    """Retourne le mapping topic_id -> database_key."""
    settings = load_settings()
    # Convertir les cles en int (JSON les stocke en string)
    return {int(k): v for k, v in settings.get("topic_to_database", {}).items()}


def set_topic_mapping(topic_id: int, db_key: str):
    """Associe un topic a une database."""
    settings = load_settings()
    settings["topic_to_database"][str(topic_id)] = db_key
    save_settings(settings)


def remove_topic_mapping(topic_id: int):
    """Supprime un mapping topic."""
    settings = load_settings()
    settings["topic_to_database"].pop(str(topic_id), None)
    save_settings(settings)


def is_admin(user_id: int) -> bool:
    """Verifie si l'utilisateur est admin."""
    return user_id in get_admin_ids()


def get_databases():
    """Retourne le dictionnaire des databases."""
    settings = load_settings()
    return settings.get("databases", {})


def get_database_id(db_key: str):
    """Retourne l'ID d'une database."""
    databases = get_databases()
    db_info = databases.get(db_key)
    if isinstance(db_info, dict):
        return db_info.get("id")
    return db_info  # Compatibilite si c'est juste l'ID


def add_database(name: str, db_id: str, schema: dict = None):
    """Ajoute une database."""
    settings = load_settings()
    if "databases" not in settings:
        settings["databases"] = {}
    settings["databases"][name] = {
        "id": db_id,
        "schema": schema or {},
    }
    save_settings(settings)


def remove_database(name: str):
    """Supprime une database."""
    settings = load_settings()
    settings.get("databases", {}).pop(name, None)
    # Supprimer aussi les topics lies
    topic_mapping = settings.get("topic_to_database", {})
    to_remove = [k for k, v in topic_mapping.items() if v == name]
    for k in to_remove:
        topic_mapping.pop(k)
    save_settings(settings)


def update_database_schema(name: str, schema: dict):
    """Met a jour le schema d'une database."""
    settings = load_settings()
    if name in settings.get("databases", {}):
        if isinstance(settings["databases"][name], dict):
            settings["databases"][name]["schema"] = schema
        else:
            settings["databases"][name] = {"id": settings["databases"][name], "schema": schema}
        save_settings(settings)


def get_database_schema_from_settings(name: str):
    """Recupere le schema stocke d'une database."""
    settings = load_settings()
    db_info = settings.get("databases", {}).get(name)
    if isinstance(db_info, dict):
        return db_info.get("schema", {})
    return {}
