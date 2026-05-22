"""
Конфигурация бота.
Все секреты лучше вынести в .env (см. .env.example).
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Telegram ──────────────────────────────────────────────────────────────────
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

# ── ЮMoney ────────────────────────────────────────────────────────────────────
YOOMONEY_WALLET: str = os.getenv("YOOMONEY_WALLET", "")   # номер кошелька, напр. 4100116075156746
YOOMONEY_SECRET: str = os.getenv("YOOMONEY_SECRET", "")   # секрет из настроек HTTP-уведомлений

# ── Сервер для приёма уведомлений ─────────────────────────────────────────────
# Должен быть доступен извне! Для теста используй ngrok:
#   ngrok http 8080  →  скопируй https://xxxx.ngrok-free.app
WEBHOOK_HOST: str = os.getenv("WEBHOOK_HOST", "https://your-server.com")
WEBHOOK_PORT: int = int(os.getenv("WEBHOOK_PORT", "8080"))

# ── Каталог товаров ───────────────────────────────────────────────────────────
# Добавляй сколько угодно товаров в этот словарь.
# "file" — путь к файлу относительно папки с ботом.
PRODUCTS: dict = {
    "product_1": {
        "name": "📘 Гайд по Python",
        "description": "Полный гайд по Python для начинающих. 80 страниц, примеры кода, задания.",
        "price": 299.0,
        "file": "files/python_guide.pdf",
    },
    "product_2": {
        "name": "🎨 UI Kit для Figma",
        "description": "Готовый UI Kit с 200+ компонентами. Тёмная и светлая тема.",
        "price": 499.0,
        "file": "files/ui_kit.zip",
    },
    "product_3": {
        "name": "📊 Шаблон финансового трекера",
        "description": "Excel-таблица для учёта доходов и расходов с графиками.",
        "price": 199.0,
        "file": "files/finance_tracker.xlsx",
    },
}
