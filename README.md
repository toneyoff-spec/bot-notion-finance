# Bot Telegram -> Sirenmy Finance

Chaque message envoye au bot devient une ligne dans Sirenmy > Finance > Compta > Flux (plus de Notion).

Sans initiales de créatrice, le bot propose des boutons pour la choisir.

Exemples : `Hiffa 114 jm` · `ads 250 ADS am` · `+2456 rentrée lm` · `hier Lea 80 am` · `/annuler` · `/bilan`

Heberge sur Vercel (`api/webhook.py`). Variables : `TELEGRAM_BOT_TOKEN`, `ADMIN_IDS` (ids Telegram autorises),
`FIN_INGEST_URL`, `FIN_INGEST_KEY`. Apres le deploiement, ouvrir une fois `/api/setup` pour brancher Telegram.
