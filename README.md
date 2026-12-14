# Bot Notion Finance Tracker

Bot Telegram pour ajouter des entrees dans des databases Notion.

## Installation

### 1. Prerequis

- Python 3.10+
- Un bot Telegram (cree via [@BotFather](https://t.me/BotFather))
- Une integration Notion (creee sur [notion.so/my-integrations](https://notion.so/my-integrations))

### 2. Installation des dependances

```bash
pip install -r requirements.txt
```

### 3. Configuration

Copier `.env.example` en `.env` et remplir :

```env
# Token du bot Telegram (de @BotFather)
TELEGRAM_BOT_TOKEN=votre_token_ici

# Cle API Notion (de notion.so/my-integrations)
NOTION_API_KEY=ntn_xxxxx
```

### 4. Connecter l'integration Notion

Pour chaque database Notion que tu veux utiliser :
1. Ouvre la database dans Notion
2. Clique sur "..." en haut a droite
3. "Connexions" > Ajoute ton integration

### 5. Lancer le bot

```bash
python bot.py
```

---

## Commandes

### Commandes utilisateur

| Commande | Description |
|----------|-------------|
| `/add` | Ajouter une entree dans la database du topic |
| `/refresh` | Rafraichir le schema depuis Notion (nouvelles colonnes) |
| `/schema` | Afficher le schema de la database du topic |
| `/topicid` | Afficher l'ID du topic actuel |
| `/cancel` | Annuler l'operation en cours |
| `/help` | Afficher l'aide |

### Commandes admin

| Commande | Description |
|----------|-------------|
| `/adddb <nom> <id>` | Ajouter une database Notion |
| `/removedb <nom>` | Supprimer une database |
| `/settopic <nom>` | Lier ce topic a une database |
| `/removetopic` | Supprimer le mapping du topic |
| `/config` | Afficher la configuration actuelle |

---

## Configuration initiale

### Etape 1 : Ajouter une database

Dans n'importe quel chat avec le bot :

```
/adddb expenses 742fa161cdee83358acb814e69278aa8
```

- `expenses` : nom court pour identifier la database
- `742fa161...` : ID de la database Notion (32 caracteres, sans tirets)

**Trouver l'ID d'une database :**
1. Ouvre la database dans le navigateur
2. L'URL ressemble a : `https://notion.so/Ma-Database-abc123def456?v=xyz`
3. L'ID est la partie de 32 caracteres apres le nom

### Etape 2 : Lier un topic a une database

Dans le topic Telegram que tu veux utiliser :

```
/settopic expenses
```

### Etape 3 : Utiliser

Dans le topic configure :

```
/add
```

Le bot pose les questions basees sur le schema Notion et cree l'entree.

---

## Types de proprietes supportes

| Type Notion | Support |
|-------------|---------|
| Title | Oui |
| Text (rich_text) | Oui |
| Number | Oui |
| Select | Oui (affiche les options) |
| Multi-select | Oui (separer par virgules) |
| Date | Oui (format YYYY-MM-DD) |
| Checkbox | Oui (oui/non) |
| URL | Oui |
| Email | Oui |
| Phone | Oui |
| Relation | Oui (taper le nom exact) |
| Formula | Ignore (calcule auto) |
| Rollup | Ignore (calcule auto) |
| Created time | Ignore (auto) |
| Last edited | Ignore (auto) |

---

## Rafraichir le schema

Si tu modifies la structure de ta database Notion (ajout/suppression de colonnes) :

```
/refresh
```

Le bot rechargera le schema depuis Notion.

---

## Fichiers

| Fichier | Description |
|---------|-------------|
| `bot.py` | Bot Telegram principal |
| `config.py` | Configuration (charge le .env) |
| `notion_client.py` | Client API Notion |
| `settings.py` | Gestion des settings persistants |
| `settings.json` | Configuration persistante (databases, mappings) |
| `.env` | Variables d'environnement (tokens) |

---

## Modifier l'admin

L'ID admin Telegram est defini dans `settings.py` :

```python
ADMIN_USER_ID = 6239052799
```

Pour trouver ton ID Telegram, utilise [@userinfobot](https://t.me/userinfobot).

---

## Hebergement sur Vercel (webhook)

Le bot tourne en fonction serverless : `api/webhook.py` recoit les messages Telegram, `api/setup.py` branche le webhook.
Les reglages (databases, topics, admins) et l'etat des conversations sont stockes cote CRM (fonction `bot-store`).

Variables d'environnement Vercel : `TELEGRAM_BOT_TOKEN`, `NOTION_API_KEY`, `ADMIN_IDS`, `FIN_INGEST_URL`, `FIN_INGEST_KEY`.
Apres le deploiement, ouvrir une fois `https://<domaine>/api/setup` (branche Telegram sur Vercel ; l'ancienne instance en polling s'arrete de recevoir).
