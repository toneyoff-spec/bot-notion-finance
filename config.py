
import os
from dotenv import load_dotenv

load_dotenv()

# Telegram Bot Token (de @BotFather)
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

# Notion API Key (de notion.so/my-integrations)
NOTION_API_KEY = os.getenv("NOTION_API_KEY")

# IDs des databases Notion (depuis l'URL de chaque table)
# URL format: https://notion.so/xxxxx?v=yyyyy -> xxxxx est l'ID
DATABASES = {
    "expenses": os.getenv("NOTION_DB_EXPENSES"),
    "incomes": os.getenv("NOTION_DB_INCOMES"),
    "transfers": os.getenv("NOTION_DB_TRANSFERS"),
}

# Mapping: Topic ID -> Database key
# Configure dynamiquement via /settopic dans Telegram
def get_topic_to_database():
    from settings import get_topic_mapping
    return get_topic_mapping()

# Schema des questions pour chaque database
QUESTIONS = {
    "expenses": [
        {"key": "name", "question": "Nom de la depense ?", "type": "title"},
        {"key": "amount", "question": "Montant ?", "type": "number"},
        {"key": "account", "question": "Compte ? (ex: Checking, Savings)", "type": "select"},
    ],
    "incomes": [
        {"key": "name", "question": "Source du revenu ?", "type": "title"},
        {"key": "amount", "question": "Montant ?", "type": "number"},
        {"key": "account", "question": "Compte ? (ex: Checking, Savings)", "type": "select"},
    ],
    "transfers": [
        {"key": "name", "question": "Nom du transfert ?", "type": "title"},
        {"key": "amount", "question": "Montant ?", "type": "number"},
        {"key": "from_account", "question": "Depuis quel compte ?", "type": "select"},
        {"key": "to_account", "question": "Vers quel compte ?", "type": "select"},
    ],
}

# Mapping des cles vers les noms de proprietes Notion
PROPERTY_NAMES = {
    "expenses": {
        "name": "Expense",
        "amount": "Amount",
        "account": "Account",
    },
    "incomes": {
        "name": "Income",
        "amount": "Amount",
        "account": "Accounts",
    },
    "transfers": {
        "name": "Name",
        "amount": "Amount",
        "from_account": "From Account",
        "to_account": "To Account",
    },
}
