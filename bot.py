"""
Telegram-бот для продажи цифровых товаров с оплатой через ЮMoney (физлицо).
Схема: QuickPay ссылка → пользователь платит → HTTP-уведомление → бот отдаёт файл.

Зависимости:
    pip install aiogram==3.x aiohttp python-dotenv

Запуск:
    python bot.py
"""

import asyncio
import hashlib
import hmac
import logging
import uuid
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
)
from aiogram.fsm.storage.memory import MemoryStorage

from config import (
    BOT_TOKEN,
    YOOMONEY_WALLET,
    YOOMONEY_SECRET,
    WEBHOOK_HOST,
    WEBHOOK_PORT,
    PRODUCTS,
)

# ── Логирование ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger(__name__)

# ── Инициализация бота ────────────────────────────────────────────────────────
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# ── Хранилище ожидающих платежей: {label: {user_id, product_id, amount}} ─────
pending_payments: dict[str, dict] = {}


# ─────────────────────────────────────────────────────────────────────────────
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────────────────────────────────────

def make_payment_url(label: str, amount: float, comment: str) -> str:
    """Генерирует ссылку на QuickPay форму ЮMoney."""
    import urllib.parse

    params = {
        "receiver": YOOMONEY_WALLET,
        "quickpay-form": "donate",
        "targets": comment,
        "paymentType": "AC",          # AC = банковская карта, PC = кошелёк ЮMoney
        "sum": str(amount),
        "label": label,               # наш уникальный идентификатор заказа
        "successURL": "",             # можно добавить страницу-спасибо
    }
    return "https://yoomoney.ru/quickpay/confirm.xml?" + urllib.parse.urlencode(params)


def verify_notification(data: dict) -> bool:
    """
    Проверяет подпись HTTP-уведомления от ЮMoney.
    Документация: https://yoomoney.ru/docs/payment-buttons/using-api/notifications
    """
    keys = [
        "notification_type",
        "operation_id",
        "amount",
        "currency",
        "datetime",
        "sender",
        "codepro",
        YOOMONEY_SECRET,
        data.get("label", ""),
    ]
    check_string = "&".join(str(data.get(k, "")) if k != YOOMONEY_SECRET else k for k in keys)
    # Правильная строка для подписи согласно документации ЮMoney:
    check_string = (
        f"{data.get('notification_type', '')}"
        f"&{data.get('operation_id', '')}"
        f"&{data.get('amount', '')}"
        f"&{data.get('currency', '')}"
        f"&{data.get('datetime', '')}"
        f"&{data.get('sender', '')}"
        f"&{data.get('codepro', '')}"
        f"&{YOOMONEY_SECRET}"
        f"&{data.get('label', '')}"
    )
    expected_hash = hashlib.sha1(check_string.encode("utf-8")).hexdigest()
    received_hash = data.get("sha1_hash", "")
    ok = hmac.compare_digest(expected_hash, received_hash)
    if not ok:
        log.warning("Подпись уведомления не совпала! expected=%s received=%s", expected_hash, received_hash)
    return ok


def build_catalog_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура с товарами из каталога."""
    buttons = [
        [InlineKeyboardButton(
            text=f"{p['name']} — {p['price']} ₽",
            callback_data=f"buy:{pid}",
        )]
        for pid, p in PRODUCTS.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def build_pay_keyboard(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплатить", url=url)],
        [InlineKeyboardButton(text="⬅️ Назад в каталог", callback_data="catalog")],
    ])


# ─────────────────────────────────────────────────────────────────────────────
# HANDLERS
# ─────────────────────────────────────────────────────────────────────────────

@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "👋 Привет! Это магазин цифровых товаров.\n\n"
        "Выбери товар из каталога 👇",
        reply_markup=build_catalog_keyboard(),
    )


@dp.callback_query(F.data == "catalog")
async def cb_catalog(call: CallbackQuery):
    await call.message.edit_text(
        "📦 Каталог товаров — выбери что купить:",
        reply_markup=build_catalog_keyboard(),
    )


@dp.callback_query(F.data.startswith("buy:"))
async def cb_buy(call: CallbackQuery):
    product_id = call.data.split(":", 1)[1]
    product = PRODUCTS.get(product_id)

    if not product:
        await call.answer("Товар не найден.", show_alert=True)
        return

    # Уникальный label — привязываем платёж к заказу
    label = str(uuid.uuid4())
    pending_payments[label] = {
        "user_id": call.from_user.id,
        "product_id": product_id,
        "amount": product["price"],
    }

    pay_url = make_payment_url(
        label=label,
        amount=product["price"],
        comment=f"Покупка: {product['name']}",
    )

    log.info("Новый заказ label=%s user=%s product=%s", label, call.from_user.id, product_id)

    await call.message.edit_text(
        f"🛒 *{product['name']}*\n\n"
        f"{product['description']}\n\n"
        f"💰 Цена: *{product['price']} ₽*\n\n"
        "Нажми кнопку ниже, чтобы перейти к оплате через ЮMoney.\n"
        "После оплаты файл придёт автоматически ✅",
        parse_mode="Markdown",
        reply_markup=build_pay_keyboard(pay_url),
    )
    await call.answer()


# ─────────────────────────────────────────────────────────────────────────────
# WEBHOOK — приём уведомлений от ЮMoney
# ─────────────────────────────────────────────────────────────────────────────

async def yoomoney_webhook(request: web.Request) -> web.Response:
    """
    ЮMoney шлёт POST с form-data при успешном платеже.
    Нам нужно: проверить подпись → найти заказ → отправить файл.
    """
    try:
        data = dict(await request.post())
        log.info("Получено уведомление ЮMoney: %s", data)

        # 1. Проверяем подпись
        if not verify_notification(data):
            return web.Response(status=400, text="Bad signature")

        # 2. Ищем заказ по label
        label = data.get("label", "")
        order = pending_payments.get(label)
        if not order:
            log.warning("Неизвестный label: %s", label)
            return web.Response(status=200)  # отвечаем 200, чтобы ЮMoney не повторял

        # 3. Проверяем сумму (защита от частичной оплаты)
        paid = float(data.get("amount", 0))
        expected = float(order["amount"])
        if paid < expected:
            log.warning("Сумма не совпадает: paid=%.2f expected=%.2f", paid, expected)
            await bot.send_message(
                order["user_id"],
                f"⚠️ Оплата получена, но сумма {paid} ₽ меньше ожидаемой {expected} ₽.\n"
                "Свяжитесь с поддержкой.",
            )
            return web.Response(status=200)

        # 4. Всё ок — отправляем файл покупателю
        product = PRODUCTS[order["product_id"]]
        file_path = Path(product["file"])

        if not file_path.exists():
            log.error("Файл не найден: %s", file_path)
            await bot.send_message(order["user_id"], "❌ Произошла ошибка при отправке файла. Свяжитесь с поддержкой.")
            return web.Response(status=200)

        await bot.send_document(
            chat_id=order["user_id"],
            document=FSInputFile(file_path, filename=file_path.name),
            caption=(
                f"✅ Оплата подтверждена!\n\n"
                f"🎁 Вот твой файл: *{product['name']}*\n\n"
                "Спасибо за покупку! 🙌"
            ),
            parse_mode="Markdown",
        )
        log.info("Файл отправлен: user=%s product=%s", order["user_id"], order["product_id"])

        # Удаляем из ожидающих
        del pending_payments[label]

    except Exception as e:
        log.exception("Ошибка в webhook: %s", e)

    return web.Response(status=200)


# ─────────────────────────────────────────────────────────────────────────────
# ЗАПУСК
# ─────────────────────────────────────────────────────────────────────────────

async def main():
    # aiohttp сервер для приёма уведомлений ЮMoney
    app = web.Application()
    app.router.add_post("/yoomoney/notify", yoomoney_webhook)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", WEBHOOK_PORT)
    await site.start()
    log.info("Webhook-сервер запущен на порту %d", WEBHOOK_PORT)
    log.info("URL для ЮMoney: %s/yoomoney/notify", WEBHOOK_HOST)

    # Запускаем polling бота
    log.info("Бот запущен в режиме polling")
    await dp.start_polling(bot, allowed_updates=["message", "callback_query"])


if __name__ == "__main__":
    asyncio.run(main())
