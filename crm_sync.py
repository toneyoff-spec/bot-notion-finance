"""Envoie chaque transaction creee dans Notion vers le CRM Sirenmy (Finance > Compta > Flux).

Variables d'environnement (a ajouter la ou tourne le bot) :
  FIN_INGEST_URL = https://flfmwxszfrtmxxxmlkjh.supabase.co/functions/v1/fin-ingest
  FIN_INGEST_KEY = cle secrete (table sirenmy_secrets, cle fin_ingest)
Si une variable manque ou si le CRM ne repond pas, le bot continue normalement (Notion n'est jamais bloque).
"""
import logging
import os

import httpx

logger = logging.getLogger(__name__)


def _prop(data: dict, *names):
    for n in names:
        if n in data and data[n] not in (None, ""):
            return data[n]
    return ""


async def push_to_crm(data: dict, notion_page_id: str = "") -> bool:
    url = os.getenv("FIN_INGEST_URL")
    key = os.getenv("FIN_INGEST_KEY")
    if not url or not key:
        return False

    montant = _prop(data, "Montant")
    libelle = _prop(data, "Libellé", "Libelle")
    if not montant or not libelle:
        return False  # pas une transaction de la compta (autre database)

    payload = {
        "libelle": libelle,
        "type": _prop(data, "Type") or "Dépense",
        "montant": montant,
        "categorie": _prop(data, "Catégorie", "Categorie"),
        "createtrice": _prop(data, "Créatrice", "Creatrice"),
        "date": _prop(data, "Date"),
        "notes": _prop(data, "Notes"),
        "nid": notion_page_id,
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(url, json=payload, headers={"x-ingest-key": key})
        if r.status_code != 200:
            logger.error(f"[CRM] Erreur {r.status_code}: {r.text}")
            return False
        logger.info(f"[CRM] Transaction envoyee: {r.text}")
        return True
    except Exception as e:  # ne jamais casser l'enregistrement Notion
        logger.error(f"[CRM] Echec envoi: {e}")
        return False
