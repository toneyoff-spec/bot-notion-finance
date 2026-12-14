import logging
import httpx
from settings import get_database_id, get_database_schema_from_settings, get_notion_api_key
from crm_sync import push_to_crm

logger = logging.getLogger(__name__)

NOTION_API_URL = "https://api.notion.com/v1"
NOTION_TIMEOUT = 30.0  # seconds


def get_headers(chat_id: int = None) -> dict:
    """Retourne les headers avec l'API key actuelle."""
    api_key = get_notion_api_key(chat_id)
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Notion-Version": "2022-06-28",
    }


# Log si API key presente
logger.info(f"NOTION_API_KEY presente: {bool(get_notion_api_key())}")


async def list_accessible_databases(chat_id: int = None) -> list:
    """Liste toutes les databases accessibles par l'integration."""
    url = f"{NOTION_API_URL}/search"
    logger.info(f"[Notion] Searching for accessible databases...")

    async with httpx.AsyncClient(timeout=NOTION_TIMEOUT) as client:
        response = await client.post(
            url,
            headers=get_headers(chat_id),
            json={"filter": {"property": "object", "value": "database"}}
        )

        if response.status_code != 200:
            logger.error(f"[Notion] Error listing databases: {response.text}")
            return []

        data = response.json()
        results = data.get("results", [])
        databases = []

        for db in results:
            db_id = db.get("id", "").replace("-", "")
            title_array = db.get("title", [])
            title = title_array[0].get("plain_text", "Sans nom") if title_array else "Sans nom"
            databases.append({"id": db_id, "name": title})

        logger.info(f"[Notion] Found {len(databases)} accessible databases")
        return databases


async def fetch_database_schema(db_id: str, chat_id: int = None) -> dict | None:
    """Recupere le schema d'une database Notion depuis l'API."""
    url = f"{NOTION_API_URL}/databases/{db_id}"
    logger.info(f"[Notion] GET {url}")
    logger.debug(f"[Notion] Database ID: {db_id}")

    async with httpx.AsyncClient(timeout=NOTION_TIMEOUT) as client:
        response = await client.get(url, headers=get_headers(chat_id))

        logger.info(f"[Notion] Response: {response.status_code}")
        if response.status_code != 200:
            logger.error(f"[Notion] Error: {response.text}")
            return None

        data = response.json()
        logger.debug(f"[Notion] Schema properties: {list(data.get('properties', {}).keys())}")
        return data


async def get_database_schema(db_key: str, chat_id: int = None) -> dict | None:
    """Recupere le schema d'une database par son nom."""
    logger.info(f"[Notion] get_database_schema('{db_key}')")
    db_id = get_database_id(db_key)
    logger.info(f"[Notion] Database ID resolved: {db_id}")
    if not db_id:
        logger.error(f"[Notion] Database ID not found for '{db_key}'")
        return None
    return await fetch_database_schema(db_id, chat_id)


async def get_relation_options(database_id: str, chat_id: int = None) -> list:
    """Recupere les titres des pages d'une database (pour les relations)."""
    url = f"{NOTION_API_URL}/databases/{database_id}/query"
    logger.info(f"[Notion] Getting relation options from {database_id[:8]}...")

    async with httpx.AsyncClient(timeout=NOTION_TIMEOUT) as client:
        response = await client.post(url, headers=get_headers(chat_id), json={"page_size": 100})

        if response.status_code != 200:
            logger.error(f"[Notion] Error getting relation options: {response.text}")
            return []

        data = response.json()
        results = data.get("results", [])
        options = []

        for page in results:
            props = page.get("properties", {})
            for prop_name, prop_value in props.items():
                if prop_value.get("type") == "title":
                    title_content = prop_value.get("title", [])
                    if title_content:
                        page_title = title_content[0].get("text", {}).get("content", "")
                        if page_title:
                            options.append({"name": page_title})
                    break

        logger.info(f"[Notion] Found {len(options)} relation options")
        return options


async def search_page_by_title(database_id: str, title: str, chat_id: int = None) -> str | None:
    """Cherche une page par son titre dans une database et retourne son ID."""
    url = f"{NOTION_API_URL}/databases/{database_id}/query"
    logger.info(f"[Notion] Searching for '{title}' in database {database_id[:8]}...")

    async with httpx.AsyncClient(timeout=NOTION_TIMEOUT) as client:
        # Requete sans filtre, on cherche manuellement
        response = await client.post(url, headers=get_headers(chat_id), json={"page_size": 100})

        if response.status_code != 200:
            logger.error(f"[Notion] Search error: {response.text}")
            return None

        data = response.json()
        results = data.get("results", [])

        # Chercher la page dont le titre correspond
        title_lower = title.lower().strip()
        for page in results:
            props = page.get("properties", {})
            for prop_name, prop_value in props.items():
                if prop_value.get("type") == "title":
                    title_content = prop_value.get("title", [])
                    if title_content:
                        page_title = title_content[0].get("text", {}).get("content", "")
                        if page_title.lower().strip() == title_lower:
                            logger.info(f"[Notion] Found page: {page['id']}")
                            return page["id"]

        logger.warning(f"[Notion] Page '{title}' not found in database")
        return None


async def add_to_database(db_key: str, data: dict, chat_id: int = None) -> bool:
    """Ajoute une entree dans une database Notion."""
    logger.info(f"[Notion] add_to_database('{db_key}')")
    logger.debug(f"[Notion] Data: {data}")

    db_id = get_database_id(db_key)
    if not db_id:
        logger.error(f"[Notion] Database ID not found for '{db_key}'")
        return False

    # Recuperer le schema stocke pour construire les properties
    schema = get_database_schema_from_settings(db_key)
    logger.debug(f"[Notion] Schema keys: {list(schema.keys())}")

    # Construire les properties (avec resolution des relations)
    properties = await build_properties_from_schema(schema, data, chat_id)
    logger.debug(f"[Notion] Properties built: {list(properties.keys())}")

    payload = {
        "parent": {"database_id": db_id},
        "properties": properties,
    }

    url = f"{NOTION_API_URL}/pages"
    logger.info(f"[Notion] POST {url}")

    async with httpx.AsyncClient(timeout=NOTION_TIMEOUT) as client:
        response = await client.post(url, headers=get_headers(chat_id), json=payload)

        logger.info(f"[Notion] Response: {response.status_code}")
        if response.status_code != 200:
            logger.error(f"[Notion] Error: {response.text}")
            return False

        logger.info(f"[Notion] Page created successfully")
        # Copie dans le CRM Sirenmy (Finance > Compta). Sans effet si non configure.
        try:
            await push_to_crm(data, response.json().get("id", ""))
        except Exception as e:
            logger.error(f"[CRM] {e}")
        return True


async def build_properties_from_schema(schema: dict, data: dict, chat_id: int = None) -> dict:
    """Construit les proprietes Notion a partir du schema et des donnees."""
    properties = {}

    for prop_name, value in data.items():
        prop_info = schema.get(prop_name, {})
        prop_type = prop_info.get("type", "rich_text")

        if prop_type == "title":
            properties[prop_name] = {
                "title": [{"text": {"content": str(value)}}]
            }
        elif prop_type == "number":
            try:
                properties[prop_name] = {"number": float(value)}
            except ValueError:
                properties[prop_name] = {"number": 0}
        elif prop_type == "select":
            properties[prop_name] = {"select": {"name": str(value)}}
        elif prop_type == "multi_select":
            # Supporte plusieurs valeurs separees par des virgules
            values = [v.strip() for v in str(value).split(",")]
            properties[prop_name] = {"multi_select": [{"name": v} for v in values]}
        elif prop_type == "checkbox":
            properties[prop_name] = {"checkbox": value.lower() in ["oui", "yes", "true", "1"]}
        elif prop_type == "date":
            properties[prop_name] = {"date": {"start": str(value)}}
        elif prop_type == "url":
            properties[prop_name] = {"url": str(value)}
        elif prop_type == "email":
            properties[prop_name] = {"email": str(value)}
        elif prop_type == "phone_number":
            properties[prop_name] = {"phone_number": str(value)}
        elif prop_type == "relation":
            # Chercher la page dans la database liee
            relation_db_id = prop_info.get("relation_database_id")
            if relation_db_id:
                page_id = await search_page_by_title(relation_db_id, str(value), chat_id)
                if page_id:
                    properties[prop_name] = {"relation": [{"id": page_id}]}
                else:
                    logger.warning(f"[Notion] Relation '{value}' not found, skipping {prop_name}")
            else:
                logger.warning(f"[Notion] No relation_database_id for {prop_name}")
        else:
            # rich_text par defaut
            properties[prop_name] = {
                "rich_text": [{"text": {"content": str(value)}}]
            }

    return properties


def generate_questions_from_schema(schema: dict) -> list:
    """Genere les questions a partir du schema Notion."""
    questions = []

    # Trier pour mettre le titre en premier
    sorted_props = sorted(
        schema.items(),
        key=lambda x: (0 if x[1].get("type") == "title" else 1, x[0])
    )

    for prop_name, prop_info in sorted_props:
        prop_type = prop_info.get("type")

        # Ignorer certains types non-editables
        if prop_type in ["formula", "rollup", "created_time", "created_by",
                         "last_edited_time", "last_edited_by", "unique_id"]:
            continue

        question = f"{prop_name} ?"

        # Ajouter des indications selon le type
        if prop_type == "select":
            options = prop_info.get("options", [])
            if options:
                option_names = [o.get("name", "") for o in options[:5]]
                question = f"{prop_name} ? ({', '.join(option_names)})"
        elif prop_type == "relation":
            options = prop_info.get("options", [])
            if options:
                option_names = [o.get("name", "") for o in options[:5]]
                if len(options) > 5:
                    option_names.append("...")
                question = f"{prop_name} ? ({', '.join(option_names)})"
            else:
                question = f"{prop_name} ? (nom exact)"
        elif prop_type == "checkbox":
            question = f"{prop_name} ? (oui/non)"
        elif prop_type == "date":
            question = f"{prop_name} ? (YYYY-MM-DD)"
        elif prop_type == "number":
            question = f"{prop_name} ? (nombre)"

        questions.append({
            "key": prop_name,
            "question": question,
            "type": prop_type,
        })

    return questions
