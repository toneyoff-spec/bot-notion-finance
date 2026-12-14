import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)
from config import TELEGRAM_BOT_TOKEN, get_topic_to_database
from notion_client import (
    add_to_database,
    get_database_schema,
    fetch_database_schema,
    generate_questions_from_schema,
    get_relation_options,
    list_accessible_databases,
)
from settings import (
    is_admin,
    set_topic_mapping,
    remove_topic_mapping,
    get_databases,
    add_database,
    remove_database,
    update_database_schema,
    get_database_schema_from_settings,
    get_admin_ids,
    add_admin,
    remove_admin,
    set_notion_api_key,
    get_notion_api_key,
    get_db_for_type,
    set_db_for_type,
    set_chat_name,
    list_chats,
)
import re
from datetime import date

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.DEBUG,
)
logger = logging.getLogger(__name__)

# Reduire les logs httpx (trop verbeux)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# Etats de la conversation
ANSWERING = 0


HELP_TEXT = """Bot Notion Finance Tracker

Utilisation rapide:
  +200 Salaire        → Ajoute un revenu
  -50 Restaurant      → Ajoute une depense
  -30 Cafe petit dej  → Avec description

Format: [+/-][montant] [nom] [description]

Utilise les boutons ci-dessous pour configurer."""


def get_main_keyboard(is_admin_user: bool = False):
    """Retourne le clavier principal."""
    keyboard = []

    if is_admin_user:
        keyboard.append([
            InlineKeyboardButton("🔑 Config API Notion", callback_data="menu:apikey"),
            InlineKeyboardButton("📊 Ajouter Database", callback_data="menu:adddb"),
        ])
        keyboard.append([
            InlineKeyboardButton("⚙️ Config Expenses", callback_data="menu:setdb:expenses"),
            InlineKeyboardButton("⚙️ Config Incomes", callback_data="menu:setdb:incomes"),
        ])
        keyboard.append([
            InlineKeyboardButton("📋 Voir Config", callback_data="menu:config"),
        ])

    return InlineKeyboardMarkup(keyboard) if keyboard else None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /start."""
    user_id = update.effective_user.id
    keyboard = get_main_keyboard(is_admin(user_id))

    await update.message.reply_text(HELP_TEXT, reply_markup=keyboard)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /help."""
    user_id = update.effective_user.id
    keyboard = get_main_keyboard(is_admin(user_id))

    await update.message.reply_text(HELP_TEXT, reply_markup=keyboard)


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback pour le menu principal."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    if not is_admin(user_id):
        await query.edit_message_text("Non autorise.")
        return

    chat_id = query.message.chat_id
    data = query.data.split(":")

    action = data[1] if len(data) > 1 else ""

    if action == "apikey":
        # Demander l'API key - passer en mode attente
        current_key = get_notion_api_key(chat_id)
        masked = current_key[:10] + "..." if current_key else "Non definie"

        # Stocker qu'on attend une API key pour ce chat
        context.user_data["waiting_for_api_key"] = True
        context.user_data["api_key_chat_id"] = chat_id

        keyboard = [[InlineKeyboardButton("❌ Annuler", callback_data="menu:back")]]

        await query.edit_message_text(
            f"🔑 Configuration API Notion\n\n"
            f"API actuelle: {masked}\n\n"
            f"Envoie ta cle API Notion maintenant:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif action == "adddb":
        # Verifier si l'API key est configuree
        api_key = get_notion_api_key(chat_id)
        if not api_key:
            keyboard = [
                [InlineKeyboardButton("🔑 Config API Notion", callback_data="menu:apikey")],
                [InlineKeyboardButton("« Retour", callback_data="menu:back")]
            ]
            await query.edit_message_text(
                "⚠️ API Notion non configuree.\n"
                "Configure d'abord ta cle API.",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return

        # Lister les databases
        await query.edit_message_text("Recherche des databases...")
        databases = await list_accessible_databases(chat_id)

        if not databases:
            keyboard = [[InlineKeyboardButton("« Retour", callback_data="menu:back")]]
            await query.edit_message_text(
                "Aucune database trouvee.\n"
                "Verifie que l'integration a acces a des databases.",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return

        keyboard = []
        for db in databases:
            callback_data = f"adddb:{db['id']}:{db['name'][:20]}"
            keyboard.append([InlineKeyboardButton(db["name"], callback_data=callback_data)])
        keyboard.append([InlineKeyboardButton("« Retour", callback_data="menu:back")])

        await query.edit_message_text(
            "📊 Selectionne une database a ajouter:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif action == "setdb":
        # Configurer expenses ou incomes
        db_type = data[2] if len(data) > 2 else "expenses"
        databases = get_databases()

        if not databases:
            keyboard = [[InlineKeyboardButton("« Retour", callback_data="menu:back")]]
            await query.edit_message_text(
                "Aucune database configuree.\n"
                "Ajoute d'abord une database.",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
            return

        keyboard = []
        for db_name in databases.keys():
            callback_data = f"dosetdb:{db_type}:{db_name}"
            keyboard.append([InlineKeyboardButton(db_name, callback_data=callback_data)])
        keyboard.append([InlineKeyboardButton("« Retour", callback_data="menu:back")])

        emoji = "💸" if db_type == "expenses" else "💰"
        await query.edit_message_text(
            f"{emoji} Selectionne la database pour '{db_type}':",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif action == "config":
        # Afficher la config
        expenses_db = get_db_for_type("expenses", chat_id) or "non defini"
        incomes_db = get_db_for_type("incomes", chat_id) or "non defini"
        current_key = get_notion_api_key(chat_id)
        masked = current_key[:10] + "..." if current_key else "Non definie"

        keyboard = [[InlineKeyboardButton("« Retour", callback_data="menu:back")]]

        await query.edit_message_text(
            f"📋 Configuration actuelle\n\n"
            f"🔑 API: {masked}\n"
            f"💸 Expenses: {expenses_db}\n"
            f"💰 Incomes: {incomes_db}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif action == "back":
        # Retour au menu principal
        keyboard = get_main_keyboard(True)
        await query.edit_message_text(HELP_TEXT, reply_markup=keyboard)


async def dosetdb_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback pour finaliser setdb."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    if not is_admin(user_id):
        await query.edit_message_text("Non autorise.")
        return

    chat_id = query.message.chat_id
    data = query.data.split(":")

    if len(data) < 3:
        return

    db_type = data[1]
    db_name = data[2]

    set_db_for_type(db_type, db_name, chat_id)

    emoji = "💸" if db_type == "expenses" else "💰"
    keyboard = [[InlineKeyboardButton("« Menu", callback_data="menu:back")]]

    await query.edit_message_text(
        f"{emoji} '{db_type}' configure pour '{db_name}'",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def handle_api_key_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Gere l'entree d'une API key apres clic sur le bouton."""
    if not context.user_data.get("waiting_for_api_key"):
        return False  # Pas en attente d'API key

    text = update.message.text.strip()
    chat = update.message.chat
    chat_id = context.user_data.get("api_key_chat_id", chat.id)
    is_group = chat.type in ["group", "supergroup"]

    # Supprimer le message contenant la cle (securite)
    try:
        await update.message.delete()
    except Exception:
        pass

    # Nettoyer l'etat
    context.user_data["waiting_for_api_key"] = False
    context.user_data.pop("api_key_chat_id", None)

    # Verifier que ca ressemble a une API key Notion
    if not text.startswith("ntn_") and not text.startswith("secret_"):
        keyboard = get_main_keyboard(True)
        await chat.send_message(
            "❌ Cle invalide. Elle doit commencer par 'ntn_' ou 'secret_'",
            reply_markup=keyboard
        )
        return True

    # Sauvegarder la cle
    if is_group:
        set_notion_api_key(text, chat_id)
        chat_title = chat.title or "ce groupe"
        set_chat_name(chat_id, chat_title)
    else:
        set_notion_api_key(text)

    # Tester la cle
    databases = await list_accessible_databases(chat_id if is_group else None)

    keyboard = get_main_keyboard(True)
    if databases:
        await chat.send_message(
            f"✅ API key configuree!\n"
            f"📊 {len(databases)} databases accessibles",
            reply_markup=keyboard
        )
    else:
        await chat.send_message(
            "⚠️ API key sauvegardee, mais aucune database accessible.\n"
            "Verifie que l'integration a acces a des databases.",
            reply_markup=keyboard
        )

    return True


async def quick_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Gere les messages +/- pour ajouter rapidement des entrees."""
    # D'abord verifier si on attend une API key
    if await handle_api_key_input(update, context):
        return

    text = update.message.text.strip()
    chat_id = update.message.chat_id

    # Pattern: +/-montant [nom] [description]
    # Ex: +200, +200 Salaire, -50 Restaurant diner avec amis
    pattern = r'^([+-])(\d+(?:[.,]\d+)?)(?:\s+(\S+)(?:\s+(.+))?)?$'
    match = re.match(pattern, text)

    if not match:
        return  # Pas un message de transaction

    sign = match.group(1)
    amount = float(match.group(2).replace(',', '.'))
    name = match.group(3)  # Peut etre None
    description = match.group(4) or ""

    # Determiner le type (expenses ou incomes)
    if sign == '-':
        db_type = "expenses"
        emoji = "💸"
        default_name = "Depense"
    else:
        db_type = "incomes"
        emoji = "💰"
        default_name = "Revenu"

    # Utiliser le nom par defaut si non fourni
    if not name:
        name = default_name

    # Trouver la database associee (specifique au chat)
    db_name = get_db_for_type(db_type, chat_id)
    if not db_name:
        await update.message.reply_text(
            f"Database pour '{db_type}' non configuree dans ce groupe.\n"
            f"Utilise /setdb {db_type} <nom_database>"
        )
        return

    # Recuperer le schema pour trouver les bons noms de proprietes
    schema = get_database_schema_from_settings(db_name)

    if not schema:
        await update.message.reply_text("Schema non trouve. Rafraichis avec /refresh ou reajoute la database.")
        return

    # Trouver les champs par type
    title_field = None
    number_field = None
    date_field = None

    for prop_name, prop_info in schema.items():
        prop_type = prop_info.get("type")
        if prop_type == "title":
            title_field = prop_name
        elif prop_type == "number" and not number_field:
            number_field = prop_name
        elif prop_type == "date" and not date_field:
            date_field = prop_name

    # Construire les donnees avec les vrais noms de proprietes
    data = {}

    if title_field:
        if description:
            data[title_field] = f"{name} - {description}"
        else:
            data[title_field] = name

    if number_field:
        data[number_field] = amount

    if date_field:
        today = date.today().isoformat()
        data[date_field] = today

    # Ajouter dans Notion
    from notion_client import add_to_database
    success = await add_to_database(db_name, data, chat_id)

    if success:
        await update.message.reply_text(f"{emoji} {sign}{amount} {name} enregistre!")
    else:
        await update.message.reply_text("Erreur lors de l'enregistrement.")


async def setdb_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /setdb expenses|incomes <nom> - Associe un type a une database."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    chat_id = update.message.chat_id
    chat_title = update.message.chat.title or "Chat prive"

    if len(context.args) < 2:
        # Afficher l'etat actuel pour ce chat
        expenses_db = get_db_for_type("expenses", chat_id) or "non defini"
        incomes_db = get_db_for_type("incomes", chat_id) or "non defini"
        databases = get_databases()
        db_list = ", ".join(databases.keys()) if databases else "aucune"

        await update.message.reply_text(
            f"Config pour '{chat_title}':\n"
            f"  expenses -> {expenses_db}\n"
            f"  incomes -> {incomes_db}\n\n"
            f"Usage: /setdb <expenses|incomes> <nom_database>\n"
            f"Databases disponibles: {db_list}"
        )
        return

    db_type = context.args[0].lower()
    db_name = context.args[1].lower()

    if db_type not in ["expenses", "incomes"]:
        await update.message.reply_text("Type invalide. Utilise 'expenses' ou 'incomes'.")
        return

    databases = get_databases()
    if db_name not in databases:
        await update.message.reply_text(
            f"Database '{db_name}' inconnue.\n"
            f"Databases disponibles: {', '.join(databases.keys())}"
        )
        return

    set_db_for_type(db_type, db_name, chat_id)
    set_chat_name(chat_id, chat_title)
    await update.message.reply_text(f"'{db_type}' configure pour '{db_name}' dans ce groupe")


async def get_topic_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /topicid - Affiche l'ID du topic."""
    topic_id = update.message.message_thread_id
    if topic_id:
        await update.message.reply_text(f"Topic ID: {topic_id}")
    else:
        await update.message.reply_text("Ce message n'est pas dans un topic.")


async def add_entry(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /add - Demarre le questionnaire."""
    topic_id = update.message.message_thread_id

    if not topic_id:
        await update.message.reply_text("Cette commande doit etre utilisee dans un topic.")
        return ConversationHandler.END

    db_key = get_topic_to_database().get(topic_id)
    if not db_key:
        databases = get_databases()
        db_list = ", ".join(databases.keys()) if databases else "aucune"
        await update.message.reply_text(
            f"Ce topic (ID: {topic_id}) n'est pas configure.\n"
            f"Utilise /settopic <nom> dans ce topic\n"
            f"Databases disponibles: {db_list}"
        )
        return ConversationHandler.END

    # Recuperer le schema stocke
    schema = get_database_schema_from_settings(db_key)

    # Si pas de schema, le recuperer depuis Notion
    if not schema:
        await update.message.reply_text("Chargement du schema Notion...")
        schema_data = await get_database_schema(db_key, update.message.chat_id)
        if schema_data:
            props = schema_data.get("properties", {})
            schema = {}
            for prop_name, prop_info in props.items():
                prop_type = prop_info.get("type")
                schema[prop_name] = {
                    "type": prop_type,
                    "options": prop_info.get("select", {}).get("options", [])
                               or prop_info.get("multi_select", {}).get("options", []),
                }
                # Pour les relations, stocker l'ID de la database liee et les options
                if prop_type == "relation":
                    relation_info = prop_info.get("relation", {})
                    relation_db_id = relation_info.get("database_id")
                    schema[prop_name]["relation_database_id"] = relation_db_id
                    # Recuperer les noms disponibles dans la database liee
                    if relation_db_id:
                        relation_opts = await get_relation_options(relation_db_id, update.message.chat_id)
                        schema[prop_name]["options"] = relation_opts
            update_database_schema(db_key, schema)
        else:
            await update.message.reply_text(
                f"Impossible de recuperer le schema pour '{db_key}'.\n"
                "Verifie que l'integration Notion a acces a la database."
            )
            return ConversationHandler.END

    questions = generate_questions_from_schema(schema)
    if not questions:
        await update.message.reply_text(f"Pas de proprietes editables pour '{db_key}'")
        return ConversationHandler.END

    # Initialiser la session
    context.user_data["db_key"] = db_key
    context.user_data["questions"] = questions
    context.user_data["current_index"] = 0
    context.user_data["answers"] = {}
    context.user_data["topic_id"] = topic_id

    # Poser la premiere question
    first_question = questions[0]["question"]
    await update.message.reply_text(f"Question 1/{len(questions)}:\n{first_question}")

    return ANSWERING


async def handle_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Gere les reponses aux questions."""
    # Verifier qu'on est dans le bon topic
    current_topic = update.message.message_thread_id
    expected_topic = context.user_data.get("topic_id")

    if current_topic != expected_topic:
        return ANSWERING

    questions = context.user_data.get("questions", [])
    current_index = context.user_data.get("current_index", 0)
    answers = context.user_data.get("answers", {})

    # Sauvegarder la reponse
    current_question = questions[current_index]
    answer = update.message.text.strip()
    answers[current_question["key"]] = answer
    context.user_data["answers"] = answers

    # Passer a la question suivante
    next_index = current_index + 1
    context.user_data["current_index"] = next_index

    if next_index < len(questions):
        # Poser la question suivante
        next_question = questions[next_index]["question"]
        await update.message.reply_text(
            f"Question {next_index + 1}/{len(questions)}:\n{next_question}"
        )
        return ANSWERING
    else:
        # Toutes les questions sont repondues
        db_key = context.user_data.get("db_key")

        # Afficher le resume
        summary = "Resume:\n"
        for q in questions:
            summary += f"- {q['question']} {answers.get(q['key'], 'N/A')}\n"

        await update.message.reply_text(summary + "\nEnregistrement en cours...")

        # Envoyer a Notion
        success = await add_to_database(db_key, answers, update.message.chat_id)

        if success:
            await update.message.reply_text("Enregistre dans Notion !")
        else:
            await update.message.reply_text("Erreur lors de l'enregistrement dans Notion.")

        # Nettoyer
        context.user_data.clear()
        return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /cancel - Annule l'operation."""
    context.user_data.clear()
    await update.message.reply_text("Operation annulee.")
    return ConversationHandler.END


async def schema(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /schema - Affiche le schema Notion du topic."""
    topic_id = update.message.message_thread_id
    db_key = get_topic_to_database().get(topic_id)

    if not db_key:
        await update.message.reply_text("Topic non configure.")
        return

    schema_data = await get_database_schema(db_key, update.message.chat_id)
    if schema_data:
        props = schema_data.get("properties", {})
        text = f"Schema de '{db_key}':\n\n"
        for name, details in props.items():
            prop_type = details.get("type", "unknown")
            text += f"- {name}: {prop_type}\n"
        await update.message.reply_text(text)
    else:
        await update.message.reply_text("Impossible de recuperer le schema.")


async def refresh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /refresh - Rafraichit le schema depuis Notion."""
    topic_id = update.message.message_thread_id
    db_key = get_topic_to_database().get(topic_id)

    if not db_key:
        await update.message.reply_text("Topic non configure.")
        return

    await update.message.reply_text(f"Rafraichissement du schema '{db_key}'...")

    schema_data = await get_database_schema(db_key, update.message.chat_id)
    if schema_data:
        props = schema_data.get("properties", {})
        schema = {}
        for prop_name, prop_info in props.items():
            prop_type = prop_info.get("type")
            schema[prop_name] = {
                "type": prop_type,
                "options": prop_info.get("select", {}).get("options", [])
                           or prop_info.get("multi_select", {}).get("options", []),
            }
            # Pour les relations, stocker l'ID de la database liee et les options
            if prop_type == "relation":
                relation_info = prop_info.get("relation", {})
                relation_db_id = relation_info.get("database_id")
                schema[prop_name]["relation_database_id"] = relation_db_id
                # Recuperer les noms disponibles dans la database liee
                if relation_db_id:
                    relation_opts = await get_relation_options(relation_db_id, update.message.chat_id)
                    schema[prop_name]["options"] = relation_opts

        update_database_schema(db_key, schema)

        # Afficher le resume
        text = f"Schema '{db_key}' mis a jour!\n\nProprietes:\n"
        for prop_name, prop_info in schema.items():
            prop_type = prop_info.get("type")
            if prop_type not in ["formula", "rollup", "created_time", "created_by",
                                 "last_edited_time", "last_edited_by", "unique_id"]:
                text += f"  - {prop_name}: {prop_type}\n"
        await update.message.reply_text(text)
    else:
        await update.message.reply_text("Erreur lors du rafraichissement.")


async def settopic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /settopic <nom> - Lie ce topic a une database."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    topic_id = update.message.message_thread_id
    if not topic_id:
        await update.message.reply_text("Cette commande doit etre utilisee dans un topic.")
        return

    databases = get_databases()
    db_list = list(databases.keys())

    if not context.args:
        if not db_list:
            await update.message.reply_text(
                "Aucune database configuree.\n"
                "Utilise /adddb pour en ajouter."
            )
            return

        # Creer les boutons
        keyboard = []
        for db_name in db_list:
            # callback_data format: settopic:{topic_id}:{db_name}
            callback_data = f"settopic:{topic_id}:{db_name}"
            keyboard.append([InlineKeyboardButton(db_name, callback_data=callback_data)])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "Selectionne la database pour ce topic:",
            reply_markup=reply_markup
        )
        return

    db_name = context.args[0].lower()

    if db_name not in databases:
        await update.message.reply_text(
            f"Database inconnue: {db_name}\n"
            f"Databases disponibles: {', '.join(db_list)}"
        )
        return

    set_topic_mapping(topic_id, db_name)
    await update.message.reply_text(f"Topic {topic_id} configure pour '{db_name}'")


async def settopic_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback pour la selection d'une database via bouton pour settopic."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    if not is_admin(user_id):
        await query.edit_message_text("Non autorise.")
        return

    # Parser callback_data: settopic:{topic_id}:{db_name}
    data = query.data.split(":")
    if len(data) < 3:
        await query.edit_message_text("Erreur: donnees invalides.")
        return

    topic_id = int(data[1])
    db_name = data[2]

    set_topic_mapping(topic_id, db_name)
    await query.edit_message_text(f"Topic {topic_id} configure pour '{db_name}'")


async def removetopic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /removetopic - Supprime le mapping de ce topic."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    topic_id = update.message.message_thread_id
    if not topic_id:
        await update.message.reply_text("Cette commande doit etre utilisee dans un topic.")
        return

    remove_topic_mapping(topic_id)
    await update.message.reply_text(f"Topic {topic_id} supprime de la configuration.")


async def adddb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /adddb - Ajoute une database Notion."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    # Si pas d'arguments, lister les databases accessibles avec boutons
    if not context.args:
        chat_id = update.message.chat_id
        await update.message.reply_text("Recherche des databases accessibles...")
        databases = await list_accessible_databases(chat_id)

        if not databases:
            await update.message.reply_text(
                "Aucune database trouvee.\n"
                "Verifie que l'integration Notion a acces a au moins une database."
            )
            return

        # Creer les boutons
        keyboard = []
        for db in databases:
            # callback_data format: adddb:{db_id}:{db_name}
            callback_data = f"adddb:{db['id']}:{db['name'][:20]}"
            keyboard.append([InlineKeyboardButton(db["name"], callback_data=callback_data)])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "Selectionne une database a ajouter:",
            reply_markup=reply_markup
        )
        return

    # Mode manuel: /adddb <nom> <id>
    if len(context.args) >= 2:
        db_name = context.args[0].lower()
        db_id = context.args[1]
        await _add_database_by_id(update.message, db_name, db_id, chat_id)


async def adddb_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback pour la selection d'une database via bouton."""
    query = update.callback_query
    await query.answer()

    user_id = update.effective_user.id
    if not is_admin(user_id):
        await query.edit_message_text("Non autorise.")
        return

    # Parser callback_data: adddb:{db_id}:{db_name}
    data = query.data.split(":")
    if len(data) < 3:
        await query.edit_message_text("Erreur: donnees invalides.")
        return

    db_id = data[1]
    db_name = data[2].lower().replace(" ", "_")

    chat_id = query.message.chat_id
    await query.edit_message_text(f"Ajout de '{db_name}'...")
    await _add_database_by_id(query.message, db_name, db_id, chat_id)


async def _add_database_by_id(message, db_name: str, db_id: str, chat_id: int = None):
    """Ajoute une database par son ID."""
    await message.reply_text(f"Verification de la database '{db_name}'...")

    # Recuperer le schema depuis Notion
    schema_data = await fetch_database_schema(db_id, chat_id)

    if not schema_data:
        await message.reply_text(
            "Impossible de recuperer le schema.\n"
            "Verifie que:\n"
            "- L'ID est correct\n"
            "- L'integration Notion a acces a cette database"
        )
        return

    # Extraire les proprietes du schema
    props = schema_data.get("properties", {})
    schema = {}
    for prop_name, prop_info in props.items():
        prop_type = prop_info.get("type")
        schema[prop_name] = {
            "type": prop_type,
            "options": prop_info.get("select", {}).get("options", [])
                       or prop_info.get("multi_select", {}).get("options", []),
        }
        # Pour les relations, stocker l'ID de la database liee et les options
        if prop_type == "relation":
            relation_info = prop_info.get("relation", {})
            relation_db_id = relation_info.get("database_id")
            schema[prop_name]["relation_database_id"] = relation_db_id
            # Recuperer les noms disponibles dans la database liee
            if relation_db_id:
                relation_opts = await get_relation_options(relation_db_id, chat_id)
                schema[prop_name]["options"] = relation_opts

    # Sauvegarder
    add_database(db_name, db_id, schema)

    # Afficher le resume
    text = f"Database '{db_name}' ajoutee!\n\nProprietes:\n"
    for prop_name, prop_info in schema.items():
        text += f"  - {prop_name}: {prop_info['type']}\n"

    text += "\nUtiliser pour quel type de transaction ?"

    # Boutons pour choisir le type
    keyboard = [
        [
            InlineKeyboardButton("Depenses (-)", callback_data=f"setdbtype:expenses:{db_name}"),
            InlineKeyboardButton("Revenus (+)", callback_data=f"setdbtype:incomes:{db_name}"),
        ],
        [InlineKeyboardButton("Les deux", callback_data=f"setdbtype:both:{db_name}")],
        [InlineKeyboardButton("Ignorer", callback_data="setdbtype:skip")],
    ]

    await message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))


async def setdbtype_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Callback pour associer une database a un type (expenses/incomes)."""
    query = update.callback_query
    await query.answer()

    data = query.data.split(":")
    if len(data) < 2:
        return

    action = data[1]
    chat_id = query.message.chat_id

    if action == "skip":
        await query.edit_message_text(
            query.message.text + "\n\nConfiguration ignoree. "
            "Tu peux configurer plus tard via le menu."
        )
        return

    db_name = data[2] if len(data) > 2 else None
    if not db_name:
        await query.edit_message_text("Erreur: nom de database manquant.")
        return

    if action == "expenses":
        set_db_for_type("expenses", db_name, chat_id)
        await query.edit_message_text(
            query.message.text + f"\n\n'{db_name}' configure pour les depenses (-)"
        )
    elif action == "incomes":
        set_db_for_type("incomes", db_name, chat_id)
        await query.edit_message_text(
            query.message.text + f"\n\n'{db_name}' configure pour les revenus (+)"
        )
    elif action == "both":
        set_db_for_type("expenses", db_name, chat_id)
        set_db_for_type("incomes", db_name, chat_id)
        await query.edit_message_text(
            query.message.text + f"\n\n'{db_name}' configure pour depenses ET revenus"
        )


async def removedb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /removedb <nom> - Supprime une database."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    if not context.args:
        databases = get_databases()
        if databases:
            await update.message.reply_text(
                f"Usage: /removedb <nom>\n"
                f"Databases: {', '.join(databases.keys())}"
            )
        else:
            await update.message.reply_text("Aucune database configuree.")
        return

    db_name = context.args[0].lower()
    databases = get_databases()

    if db_name not in databases:
        await update.message.reply_text(f"Database inconnue: {db_name}")
        return

    remove_database(db_name)
    await update.message.reply_text(f"Database '{db_name}' supprimee.")


async def config(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /config - Affiche la configuration actuelle."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    databases = get_databases()
    topic_mapping = get_topic_to_database()

    text = "Configuration actuelle:\n\n"
    text += "Databases Notion:\n"
    if databases:
        for name, info in databases.items():
            db_id = info.get("id", info) if isinstance(info, dict) else info
            short_id = db_id[:8] + "..." if db_id else "?"
            text += f"  - {name} ({short_id})\n"
    else:
        text += "  Aucune database\n"
        text += "  Utilise /adddb <nom> <id>\n"

    text += "\nTopics:\n"
    if topic_mapping:
        for topic_id, db_key in topic_mapping.items():
            text += f"  - Topic {topic_id} -> {db_key}\n"
    else:
        text += "  Aucun topic configure\n"
        text += "  Utilise /settopic <nom> dans un topic\n"

    await update.message.reply_text(text)


async def admins_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /admins - Liste les admins."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    admin_ids = get_admin_ids()
    if admin_ids:
        text = "Admins:\n"
        for aid in admin_ids:
            text += f"  - {aid}\n"
    else:
        text = "Aucun admin configure.\nAjoute ADMIN_IDS dans .env"

    await update.message.reply_text(text)


async def add_admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /addadmin <id> - Ajoute un admin."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /addadmin <user_id>")
        return

    try:
        new_admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("L'ID doit etre un nombre.")
        return

    add_admin(new_admin_id)
    await update.message.reply_text(f"Admin {new_admin_id} ajoute.")


async def remove_admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /removeadmin <id> - Supprime un admin."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    if not context.args:
        await update.message.reply_text("Usage: /removeadmin <user_id>")
        return

    try:
        admin_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("L'ID doit etre un nombre.")
        return

    remove_admin(admin_id)
    await update.message.reply_text(f"Admin {admin_id} supprime.")


async def set_notion_key_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Commande /setnotionkey <key> - Change l'API key Notion."""
    user_id = update.effective_user.id
    if not is_admin(user_id):
        await update.message.reply_text("Non autorise.")
        return

    chat_id = update.message.chat_id
    is_group = update.message.chat.type in ["group", "supergroup"]

    # Supprimer le message contenant la cle (securite)
    if is_group and context.args:
        try:
            await update.message.delete()
        except Exception:
            pass  # Pas les droits de supprimer

    if not context.args:
        current_key = get_notion_api_key(chat_id if is_group else None)
        masked = current_key[:10] + "..." if current_key else "Non definie"
        await update.message.reply_text(
            f"API key actuelle: {masked}\n\n"
            "Usage: /setnotionkey <api_key>"
        )
        return

    new_key = context.args[0]

    if is_group:
        # Dans un groupe: API specifique au groupe
        set_notion_api_key(new_key, chat_id)
        chat_title = update.message.chat.title or "ce groupe"
        set_chat_name(chat_id, chat_title)
    else:
        # En prive: API globale
        set_notion_api_key(new_key)

    # Tester la nouvelle cle
    from notion_client import list_accessible_databases
    databases = await list_accessible_databases(chat_id if is_group else None)

    if databases:
        await update.message.reply_text(
            f"API key configuree!\n"
            f"Databases accessibles: {len(databases)}"
        )
    else:
        await update.message.reply_text(
            "API key configuree, mais aucune database accessible.\n"
            "Verifie que la cle est correcte."
        )


def build_application(persistence=None):
    """Construit l'application Telegram (polling ou webhook Vercel)."""
    builder = Application.builder().token(TELEGRAM_BOT_TOKEN)
    if persistence is not None:
        builder = builder.persistence(persistence)
    application = builder.build()

    # Conversation handler pour /add
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("add", add_entry)],
        states={
            ANSWERING: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_answer)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        per_user=True,
        per_chat=True,
        name="add_conv",
        persistent=persistence is not None,
    )

    # La conversation /add doit passer avant le handler generique (sinon il avale les reponses)
    application.add_handler(conv_handler)

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("topicid", get_topic_id))
    application.add_handler(CommandHandler("schema", schema))
    application.add_handler(CommandHandler("refresh", refresh))
    application.add_handler(CommandHandler("adddb", adddb))
    application.add_handler(CallbackQueryHandler(adddb_callback, pattern="^adddb:"))
    application.add_handler(CallbackQueryHandler(setdbtype_callback, pattern="^setdbtype:"))
    application.add_handler(CallbackQueryHandler(menu_callback, pattern="^menu:"))
    application.add_handler(CallbackQueryHandler(dosetdb_callback, pattern="^dosetdb:"))
    application.add_handler(CommandHandler("removedb", removedb))
    application.add_handler(CommandHandler("settopic", settopic))
    application.add_handler(CallbackQueryHandler(settopic_callback, pattern="^settopic:"))
    application.add_handler(CommandHandler("removetopic", removetopic))
    application.add_handler(CommandHandler("config", config))
    application.add_handler(CommandHandler("admins", admins_list))
    application.add_handler(CommandHandler("addadmin", add_admin_cmd))
    application.add_handler(CommandHandler("removeadmin", remove_admin_cmd))
    application.add_handler(CommandHandler("setnotionkey", set_notion_key_cmd))
    application.add_handler(CommandHandler("setdb", setdb_cmd))

    # Handler pour les messages texte (API key ou +/- ajout rapide)
    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        quick_add
    ))

    return application


def main():
    """Lance le bot en polling (hebergement classique)."""
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN non defini dans .env")
        return
    application = build_application()
    logger.info("Bot demarre...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
