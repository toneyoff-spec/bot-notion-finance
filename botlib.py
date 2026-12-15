"""Bot Telegram -> Sirenmy Finance (Compta > Flux). Sans dependance : uniquement la bibliotheque standard."""
import hashlib
import json
import os
import re
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
INGEST_URL = os.getenv("FIN_INGEST_URL", "")
INGEST_KEY = os.getenv("FIN_INGEST_KEY", "")
ADMIN_IDS = {int(x) for x in re.findall(r"\d+", os.getenv("ADMIN_IDS", ""))}
STORE_URL = INGEST_URL.replace("/fin-ingest", "/bot-store")

CATS = {"software": "Software", "soft": "Software", "chatter": "Chatter", "chatting": "Chatter",
        "va": "VA", "ads": "ADS", "ad": "ADS"}

HELP = ("1) /creatrice : choisis la créatrice (ou Agence), elle reste active.\n"
        "2) Écris ensuite la dépense : « -100 chatting » · « -65 Hari » · « +1000 OF » · « hier Lea 80 ».\n"
        "Les dépenses sont en $ ; ajoute € pour une dépense en euros : « -65€ Hari ».\n"
        "Pour une autre créatrice juste une fois, ajoute ses initiales : « Hiffa 114 jm ».\n"
        "/annuler retire la dernière · /bilan résume le mois.\nCréatrices : {crea}")


def webhook_secret() -> str:
    return hashlib.sha256(("wh:" + TOKEN).encode()).hexdigest()[:40]


def _post(url, body, headers=None, timeout=15):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def ingest(body):
    return _post(INGEST_URL, body, {"x-ingest-key": INGEST_KEY})


def store(op, key, value=None):
    return _post(STORE_URL, {"op": op, "key": key, "value": value}, {"x-ingest-key": INGEST_KEY})


def tg(method, body):
    return _post(f"https://api.telegram.org/bot{TOKEN}/{method}", body)


def reply(msg, text, keyboard=None, quote=False):
    body = {"chat_id": msg["chat"]["id"], "text": text}
    if quote:
        body["reply_to_message_id"] = msg["message_id"]
    if msg.get("is_topic_message") and msg.get("message_thread_id"):
        body["message_thread_id"] = msg["message_thread_id"]
    if keyboard:
        body["reply_markup"] = {"inline_keyboard": keyboard}
    try:
        return tg("sendMessage", body)
    except Exception as e:
        print("[tg] sendMessage:", repr(e))


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn").strip()


def paris_day(offset=0):
    # Heure de Paris sans base de fuseaux : UTC+1 (hiver) / UTC+2 (ete, dernier dimanche de mars -> octobre)
    now = datetime.now(timezone.utc)
    y = now.year
    def last_sun(m):
        d = datetime(y, m, 31 if m in (3, 10) else 30, 1, tzinfo=timezone.utc)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    off = 2 if last_sun(3) <= now < last_sun(10) else 1
    return (now + timedelta(hours=off, days=offset)).strftime("%Y-%m-%d")


def eur(n, cur="€"):
    return f"{n:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",") + " " + cur


def parse(text, creators):
    date, typ, amt, cat, cid, dev = paris_day(), "Dépense", None, "", "", "$"
    rest = []
    for t in text.split():
        n = norm(t)
        if n == "hier":
            date = paris_day(-1); continue
        if n == "avant-hier":
            date = paris_day(-2); continue
        if re.fullmatch(r"(€|eur|euros?)", n):
            dev = "€"; continue
        if re.fullmatch(r"(\$|usd|dollars?)", n):
            dev = "$"; continue
        m = re.fullmatch(r"([+-]?)(€|\$)?(\d+(?:[.,]\d+)?)(€|\$)?", t)
        if amt is None and m:
            amt = abs(float(m.group(3).replace(",", ".")))
            if "€" in (m.group(2), m.group(4)):
                dev = "€"
            if "$" in (m.group(2), m.group(4)):
                dev = "$"
            if t.startswith("+"):
                typ = "Rentrée"
            continue
        if re.fullmatch(r"(rentree|entree|vente|revenu)s?", n):
            typ = "Rentrée"; continue
        if re.fullmatch(r"depenses?", n):
            typ = "Dépense"; continue
        if n in CATS and not cat:
            cat = CATS[n]; continue
        if not cid:
            hit = None
            for c in creators:
                nn = norm(c["nom"]); ini = "".join(w[0] for w in nn.split())
                if n == nn or n == ini or nn.split()[0] == n or (len(n) > 2 and nn.startswith(n)):
                    hit = c; break
            if not hit and n == "ag":
                hit = next((c for c in creators if c.get("ag")), None)
            if hit:
                cid = hit["id"]; continue
        rest.append(t)
    return {"date": date, "type": typ, "amount": amt, "cat": cat, "cid": cid, "dev": dev, "label": " ".join(rest) or typ}


def _extra_admins():
    try:
        return {int(x) for x in json.loads((store("get", "admins") or {}).get("value") or "[]")}
    except Exception:
        return set()


def _keyboard(creators, mid):
    btns = [{"text": c["nom"], "callback_data": f"c|{mid}|{c['id']}"} for c in creators]
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([{"text": "Sans créatrice", "callback_data": f"c|{mid}|-"}, {"text": "✕ Annuler", "callback_data": f"x|{mid}|-"}])
    return rows


def _confirm_text(p, who, cat=""):
    sign = "+" if p["type"] == "Rentrée" else "-"
    cur = "€" if p["type"] == "Rentrée" else p.get("dev", "$")
    return f"💸 {sign}{eur(p['amount'], cur)} {p['label']} enregistré\n👤 {who or 'sans créatrice'}" + (f"\n🏷️ {cat}" if cat else "")


def _sel_keyboard(creators):
    btns = [{"text": c["nom"], "callback_data": f"s|0|{c['id']}"} for c in creators]
    return [btns[i:i + 2] for i in range(0, len(btns), 2)]


def _selected(chat, creators):
    cid = (store("get", "sel_" + chat) or {}).get("value")
    return next((c for c in creators if c["id"] == cid), None) if cid else None


def handle_callback(cb):
    uid = (cb.get("from") or {}).get("id")
    if uid not in ADMIN_IDS and uid not in _extra_admins():
        return
    msg = cb.get("message") or {}
    chat = str(msg.get("chat", {}).get("id"))
    try:
        kind, mid, cid = (cb.get("data") or "").split("|", 2)
    except ValueError:
        return
    if kind == "s":
        creators = ingest({"op": "creators"}).get("creators", [])
        c = next((x for x in creators if x["id"] == cid), None)
        if not c:
            tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Créatrice introuvable."})
            return
        store("put", "sel_" + chat, cid)
        tg("editMessageText", {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"],
                               "text": f"👤 {c['nom']} sélectionnée\nÉcris : -100 chatting · +1000 OF"})
        tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": f"{c['nom']} sélectionnée"})
        return
    key = f"pend_{chat}_{mid}"
    raw = (store("get", key) or {}).get("value")
    edit = {"chat_id": msg["chat"]["id"], "message_id": msg["message_id"]}
    if not raw:
        tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Déjà traité."})
        return
    store("put", key, "")
    p = json.loads(raw)
    if kind == "x":
        tg("editMessageText", {**edit, "text": "✕ Annulé, rien n’a été enregistré."})
        tg("answerCallbackQuery", {"callback_query_id": cb["id"]})
        return
    r = ingest({"libelle": p["label"], "type": p["type"], "montant": p["amount"], "categorie": p["cat"], "devise": p.get("dev", "$"),
                "createtrice_id": "" if cid == "-" else cid, "date": p["date"], "nid": f"tg{p['uid']}", "src": "telegram"})
    if not r.get("ok"):
        tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Erreur d’enregistrement."})
        return
    if not r.get("dup"):
        store("put", "last_" + chat, r["path"])
    tg("editMessageText", {**edit, "text": _confirm_text(p, r.get("crea"), r.get("categorie"))})
    tg("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Enregistré"})


def handle(update):
    if update.get("callback_query"):
        return handle_callback(update["callback_query"])
    msg = update.get("message") or update.get("edited_message")
    if not msg or not msg.get("text"):
        return
    uid = (msg.get("from") or {}).get("id")
    private = msg["chat"].get("type") == "private"
    text = msg["text"].strip()
    extra = _extra_admins()
    if uid not in ADMIN_IDS and uid not in extra:
        if private:
            reply(msg, f"Accès refusé. Ton identifiant Telegram : {uid}")
        return
    if text.startswith("/") and "@" in text.split()[0]:
        text = text.split()[0].split("@")[0] + text[len(text.split()[0]):]
    cmd = text.split()[0].lower() if text.startswith("/") else ""
    creators = ingest({"op": "creators"}).get("creators", [])
    chat = str(msg["chat"]["id"])

    if cmd in ("/start", "/aide", "/help"):
        def ini(n): return "".join(w[0] for w in n.split()).lower()
        return reply(msg, HELP.format(crea=", ".join(f"{c['nom']} ({ini(c['nom'])})" for c in creators)))
    if cmd == "/addadmin":
        ids = re.findall(r"\d+", text)
        if not ids:
            return reply(msg, "Usage : /addadmin <identifiant Telegram>")
        store("put", "admins", json.dumps(sorted(extra | {int(ids[0])})))
        return reply(msg, f"✓ {ids[0]} peut maintenant saisir des transactions.")
    if cmd == "/annuler":
        last = (store("get", "last_" + chat) or {}).get("value")
        if not last:
            return reply(msg, "Rien à annuler.")
        ingest({"op": "delete", "path": last})
        store("put", "last_" + chat, "")
        return reply(msg, "↩︎ Dernière transaction annulée.")
    if cmd == "/bilan":
        b = ingest({"op": "bilan"})
        return reply(msg, f"Bilan {b['month']}\nRentrées {eur(b['rentrees'])}\nDépenses {eur(b['depenses'])}\nNet {eur(b['rentrees'] - b['depenses'])}")
    if cmd in ("/creatrice", "/creatrices"):
        cur = _selected(chat, creators)
        return reply(msg, "👤 Choisis la créatrice" + (f" (actuelle : {cur['nom']})" if cur else "") + " :", _sel_keyboard(creators))
    if cmd:
        return reply(msg, "Commande inconnue. /aide")

    p = parse(text, creators)
    if not p["amount"]:
        return reply(msg, "Je n’ai pas trouvé de montant. Ex. « Hiffa 114 jm ».")
    if not p["cid"]:
        cur = _selected(chat, creators)
        if cur:
            p["cid"] = cur["id"]
    if not p["cid"]:
        mid = msg["message_id"]
        p["uid"] = update.get("update_id")
        store("put", f"pend_{chat}_{mid}", json.dumps(p))
        return reply(msg, f"{p['type']} {eur(p['amount'], '€' if p['type'] == 'Rentrée' else p['dev'])} · {p['label']} · {p['date']}\nPour quelle créatrice ?", _keyboard(creators, mid))
    r = ingest({"libelle": p["label"], "type": p["type"], "montant": p["amount"], "categorie": p["cat"], "devise": p.get("dev", "$"),
                "createtrice_id": p["cid"], "date": p["date"], "nid": f"tg{update.get('update_id')}", "src": "telegram"})
    if not r.get("ok"):
        return reply(msg, "Erreur d’enregistrement.")
    if not r.get("dup"):
        store("put", "last_" + chat, r["path"])
    reply(msg, _confirm_text(p, r.get("crea"), r.get("categorie")), quote=True)
