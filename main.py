"""
╔══════════════════════════════════════════════════════════════════════════════╗
║                        AXILO MARKET — TELEGRAM BOT                          ║
║                    Полнофункциональный магазин-бот                           ║
║                                                                              ║
║  Возможности:                                                                ║
║  • Каталог товаров с категориями, фото, описаниями                          ║
║  • Оплата через CryptoBot (USDT) и внутренний баланс                        ║
║  • История заказов, статусы, уведомления                                    ║
║  • Манибэк запросы                                                           ║
║  • Тикет-поддержка с диалогом                                                ║
║  • Полная админ-панель с аналитикой                                          ║
║  • Массовые рассылки                                                         ║
║  • Управление пользователями (бан/разбан/баланс)                            ║
║  • Экспорт данных                                                            ║
║  • Антиспам middleware                                                       ║
║  • Планировщик задач                                                         ║
╚══════════════════════════════════════════════════════════════════════════════╝

Версия: 3.0.1 (исправленная)
"""

import asyncio
import logging
import sqlite3
import aiohttp
import os
import csv
import io
import re
import json
import time
import random
import string
import hashlib
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple, Any, Union
from contextlib import asynccontextmanager
from functools import wraps

from aiogram import Bot, Dispatcher, types, F, BaseMiddleware
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    Message, CallbackQuery, BufferedInputFile
)
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        НАСТРОЙКИ И КОНФИГУРАЦИЯ                             ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

BOT_TOKEN         = "8760306277:AAHK_CgJqkFFGd4XudUnsfTH2gVNdCoSKpY"
CRYPTO_BOT_TOKEN  = "594290:AAjdn2LymMCuFD6l6IU2EqbnVN5KP0LF1V2"
ADMIN_IDS         = [8737244118]

CRYPTO_PAY_API    = "https://pay.crypt.bot/api"
BACKUP_DIR        = "backups"
DB_PATH           = "shopp.db"


SHOP_NAME         = "Katana Shop"
SHOP_CURRENCY     = "USDT"
SHOP_SYMBOL       = "$"
MIN_WITHDRAW      = 5.0
MAX_CART_ITEMS    = 20
ITEMS_PER_PAGE    = 5
ORDERS_PER_PAGE   = 8
USERS_PER_PAGE    = 10

REFERRAL_BONUS         = 2.0
REFERRAL_PURCHASE_PCT  = 0.05
MIN_REFERRAL_PURCHASE  = 10.0

SPAM_INTERVAL     = 1.0
SPAM_MAX_MESSAGES = 10
SPAM_WINDOW       = 60

NOTIFY_NEW_ORDER     = True
NOTIFY_NEW_SUPPORT   = True
NOTIFY_NEW_MONEYBACK = True
NOTIFY_NEW_REVIEW    = True

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp  = Dispatcher(storage=MemoryStorage())

os.makedirs(BACKUP_DIR, exist_ok=True)


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           БАЗА ДАННЫХ                                       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id              INTEGER PRIMARY KEY,
            username        TEXT    DEFAULT '',
            full_name       TEXT    DEFAULT '',
            phone           TEXT    DEFAULT '',
            balance         REAL    DEFAULT 0,
            total_spent     REAL    DEFAULT 0,
            total_orders    INTEGER DEFAULT 0,
            referral_code   TEXT    UNIQUE,
            referred_by     INTEGER DEFAULT NULL,
            referral_count  INTEGER DEFAULT 0,
            referral_earned REAL    DEFAULT 0,
            is_banned       INTEGER DEFAULT 0,
            ban_reason      TEXT    DEFAULT '',
            is_admin        INTEGER DEFAULT 0,
            notify_orders   INTEGER DEFAULT 1,
            notify_promos   INTEGER DEFAULT 1,
            notify_news     INTEGER DEFAULT 1,
            language        TEXT    DEFAULT 'ru',
            registered_at   TEXT    NOT NULL,
            last_active     TEXT    NOT NULL,
            notes           TEXT    DEFAULT ''
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            emoji       TEXT    DEFAULT '📦',
            description TEXT    DEFAULT '',
            sort_order  INTEGER DEFAULT 0,
            is_active   INTEGER DEFAULT 1,
            created_at  TEXT    NOT NULL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            category_id  INTEGER NOT NULL,
            name         TEXT    NOT NULL,
            description  TEXT    DEFAULT '',
            price        REAL    NOT NULL,
            old_price    REAL    DEFAULT 0,
            stock        INTEGER DEFAULT 0,
            sku          TEXT    DEFAULT '',
            photo_id     TEXT    DEFAULT '',
            is_active    INTEGER DEFAULT 1,
            is_featured  INTEGER DEFAULT 0,
            views        INTEGER DEFAULT 0,
            rating       REAL    DEFAULT 0,
            reviews_count INTEGER DEFAULT 0,
            sort_order   INTEGER DEFAULT 0,
            created_at   TEXT    NOT NULL,
            updated_at   TEXT    NOT NULL,
            FOREIGN KEY (category_id) REFERENCES categories(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS cart (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            product_id  INTEGER NOT NULL,
            quantity    INTEGER DEFAULT 1,
            added_at    TEXT    NOT NULL,
            FOREIGN KEY (user_id)    REFERENCES users(id),
            FOREIGN KEY (product_id) REFERENCES products(id),
            UNIQUE(user_id, product_id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER NOT NULL,
            total_price   REAL    NOT NULL,
            discount      REAL    DEFAULT 0,
            promo_code    TEXT    DEFAULT '',
            payment_method TEXT   DEFAULT 'crypto',
            status        TEXT    DEFAULT 'pending',
            invoice_id    TEXT    DEFAULT '',
            admin_note    TEXT    DEFAULT '',
            delivery_info TEXT    DEFAULT '',
            created_at    TEXT    NOT NULL,
            paid_at       TEXT    DEFAULT NULL,
            completed_at  TEXT    DEFAULT NULL,
            cancelled_at  TEXT    DEFAULT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS order_items (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id    INTEGER NOT NULL,
            product_id  INTEGER NOT NULL,
            product_name TEXT   NOT NULL,
            quantity    INTEGER DEFAULT 1,
            price       REAL    NOT NULL,
            FOREIGN KEY (order_id)   REFERENCES orders(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS promocodes (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            code             TEXT    UNIQUE NOT NULL,
            discount_type    TEXT    DEFAULT 'percent',
            discount_value   REAL    DEFAULT 0,
            min_order_amount REAL    DEFAULT 0,
            max_uses         INTEGER DEFAULT 1,
            used_count       INTEGER DEFAULT 0,
            is_active        INTEGER DEFAULT 1,
            expires_at       TEXT    DEFAULT NULL,
            created_at       TEXT    NOT NULL,
            description      TEXT    DEFAULT ''
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS promo_uses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            promo_id    INTEGER NOT NULL,
            user_id     INTEGER NOT NULL,
            order_id    INTEGER DEFAULT NULL,
            used_at     TEXT    NOT NULL,
            FOREIGN KEY (promo_id) REFERENCES promocodes(id),
            FOREIGN KEY (user_id)  REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS moneybacks (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            order_id     INTEGER DEFAULT NULL,
            amount       REAL    NOT NULL,
            reason       TEXT    DEFAULT '',
            status       TEXT    DEFAULT 'pending',
            admin_note   TEXT    DEFAULT '',
            created_at   TEXT    NOT NULL,
            processed_at TEXT    DEFAULT NULL,
            processed_by INTEGER DEFAULT NULL,
            FOREIGN KEY (user_id)  REFERENCES users(id),
            FOREIGN KEY (order_id) REFERENCES orders(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            product_id  INTEGER NOT NULL,
            order_id    INTEGER DEFAULT NULL,
            rating      INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            text        TEXT    DEFAULT '',
            is_approved INTEGER DEFAULT 0,
            is_hidden   INTEGER DEFAULT 0,
            admin_reply TEXT    DEFAULT '',
            created_at  TEXT    NOT NULL,
            FOREIGN KEY (user_id)    REFERENCES users(id),
            FOREIGN KEY (product_id) REFERENCES products(id),
            UNIQUE(user_id, product_id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS favorites (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            product_id  INTEGER NOT NULL,
            added_at    TEXT    NOT NULL,
            FOREIGN KEY (user_id)    REFERENCES users(id),
            FOREIGN KEY (product_id) REFERENCES products(id),
            UNIQUE(user_id, product_id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS support_tickets (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            subject     TEXT    DEFAULT 'Обращение',
            status      TEXT    DEFAULT 'open',
            priority    TEXT    DEFAULT 'normal',
            assigned_to INTEGER DEFAULT NULL,
            created_at  TEXT    NOT NULL,
            updated_at  TEXT    NOT NULL,
            closed_at   TEXT    DEFAULT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS ticket_messages (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            ticket_id   INTEGER NOT NULL,
            user_id     INTEGER NOT NULL,
            text        TEXT    NOT NULL,
            is_admin    INTEGER DEFAULT 0,
            created_at  TEXT    NOT NULL,
            FOREIGN KEY (ticket_id) REFERENCES support_tickets(id),
            FOREIGN KEY (user_id)   REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS broadcasts (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id     INTEGER NOT NULL,
            text         TEXT    NOT NULL,
            photo_id     TEXT    DEFAULT '',
            target       TEXT    DEFAULT 'all',
            sent_count   INTEGER DEFAULT 0,
            failed_count INTEGER DEFAULT 0,
            status       TEXT    DEFAULT 'draft',
            created_at   TEXT    NOT NULL,
            sent_at      TEXT    DEFAULT NULL,
            FOREIGN KEY (admin_id) REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS referral_bonuses (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id   INTEGER NOT NULL,
            referred_id   INTEGER NOT NULL,
            bonus_type    TEXT    DEFAULT 'registration',
            amount        REAL    DEFAULT 0,
            order_id      INTEGER DEFAULT NULL,
            created_at    TEXT    NOT NULL,
            FOREIGN KEY (referrer_id) REFERENCES users(id),
            FOREIGN KEY (referred_id) REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            type        TEXT    NOT NULL,
            title       TEXT    NOT NULL,
            text        TEXT    NOT NULL,
            is_read     INTEGER DEFAULT 0,
            created_at  TEXT    NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key     TEXT PRIMARY KEY,
            value   TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS product_keys (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id  INTEGER NOT NULL,
            key_value   TEXT    NOT NULL,
            is_used     INTEGER DEFAULT 0,
            order_id    INTEGER DEFAULT NULL,
            created_at  TEXT    NOT NULL,
            used_at     TEXT    DEFAULT NULL,
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS action_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            action      TEXT    NOT NULL,
            details     TEXT    DEFAULT '',
            ip          TEXT    DEFAULT '',
            created_at  TEXT    NOT NULL
        )
    """)

    # Миграция
    existing_columns_query = "PRAGMA table_info(users)"
    c.execute(existing_columns_query)
    existing_cols = {row[1] for row in c.fetchall()}

    migrations = [
        ("referral_code",   "ALTER TABLE users ADD COLUMN referral_code   TEXT DEFAULT NULL"),
        ("referred_by",     "ALTER TABLE users ADD COLUMN referred_by     INTEGER DEFAULT NULL"),
        ("referral_count",  "ALTER TABLE users ADD COLUMN referral_count  INTEGER DEFAULT 0"),
        ("referral_earned", "ALTER TABLE users ADD COLUMN referral_earned REAL DEFAULT 0"),
        ("phone",           "ALTER TABLE users ADD COLUMN phone           TEXT DEFAULT ''"),
        ("total_spent",     "ALTER TABLE users ADD COLUMN total_spent     REAL DEFAULT 0"),
        ("total_orders",    "ALTER TABLE users ADD COLUMN total_orders    INTEGER DEFAULT 0"),
        ("is_banned",       "ALTER TABLE users ADD COLUMN is_banned       INTEGER DEFAULT 0"),
        ("ban_reason",      "ALTER TABLE users ADD COLUMN ban_reason      TEXT DEFAULT ''"),
        ("is_admin",        "ALTER TABLE users ADD COLUMN is_admin        INTEGER DEFAULT 0"),
        ("notify_orders",   "ALTER TABLE users ADD COLUMN notify_orders   INTEGER DEFAULT 1"),
        ("notify_promos",   "ALTER TABLE users ADD COLUMN notify_promos   INTEGER DEFAULT 1"),
        ("notify_news",     "ALTER TABLE users ADD COLUMN notify_news     INTEGER DEFAULT 1"),
        ("language",        "ALTER TABLE users ADD COLUMN language        TEXT DEFAULT 'ru'"),
        ("notes",           "ALTER TABLE users ADD COLUMN notes           TEXT DEFAULT ''"),
        ("balance",         "ALTER TABLE users ADD COLUMN balance         REAL DEFAULT 0"),
        ("registered_at",   f"ALTER TABLE users ADD COLUMN registered_at  TEXT DEFAULT '{datetime.now().isoformat()}'"),
        ("last_active",     f"ALTER TABLE users ADD COLUMN last_active     TEXT DEFAULT '{datetime.now().isoformat()}'"),
    ]
    for col_name, alter_sql in migrations:
        if col_name not in existing_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция {col_name}: {e}")

    # Миграция таблицы orders
    c.execute("PRAGMA table_info(orders)")
    orders_cols = {row[1] for row in c.fetchall()}
    orders_migrations = [
        ("cancelled_at", "ALTER TABLE orders ADD COLUMN cancelled_at TEXT DEFAULT NULL"),
        ("paid_at",      "ALTER TABLE orders ADD COLUMN paid_at      TEXT DEFAULT NULL"),
        ("completed_at", "ALTER TABLE orders ADD COLUMN completed_at TEXT DEFAULT NULL"),
        ("admin_note",   "ALTER TABLE orders ADD COLUMN admin_note   TEXT DEFAULT ''"),
        ("delivery_info","ALTER TABLE orders ADD COLUMN delivery_info TEXT DEFAULT ''"),
        ("invoice_id",   "ALTER TABLE orders ADD COLUMN invoice_id   TEXT DEFAULT ''"),
        ("payment_method","ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'crypto'"),
        ("promo_code",   "ALTER TABLE orders ADD COLUMN promo_code   TEXT DEFAULT ''"),
        ("discount",     "ALTER TABLE orders ADD COLUMN discount      REAL DEFAULT 0"),
    ]
    for col_name, alter_sql in orders_migrations:
        if col_name not in orders_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция orders: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция orders {col_name}: {e}")

    # Миграция таблицы support_tickets
    c.execute("PRAGMA table_info(support_tickets)")
    tickets_cols = {row[1] for row in c.fetchall()}
    tickets_migrations = [
        ("subject",     "ALTER TABLE support_tickets ADD COLUMN subject     TEXT DEFAULT 'Обращение'"),
        ("priority",    "ALTER TABLE support_tickets ADD COLUMN priority    TEXT DEFAULT 'normal'"),
        ("assigned_to", "ALTER TABLE support_tickets ADD COLUMN assigned_to INTEGER DEFAULT NULL"),
        ("closed_at",   "ALTER TABLE support_tickets ADD COLUMN closed_at   TEXT DEFAULT NULL"),
        ("updated_at",  f"ALTER TABLE support_tickets ADD COLUMN updated_at  TEXT DEFAULT '{datetime.now().isoformat()}'"),
    ]
    for col_name, alter_sql in tickets_migrations:
        if col_name not in tickets_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция support_tickets: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция support_tickets {col_name}: {e}")

    # Миграция таблицы products
    c.execute("PRAGMA table_info(products)")
    products_cols = {row[1] for row in c.fetchall()}
    products_migrations = [
        ("old_price",      "ALTER TABLE products ADD COLUMN old_price    REAL DEFAULT 0"),
        ("sku",            "ALTER TABLE products ADD COLUMN sku          TEXT DEFAULT ''"),
        ("photo_id",       "ALTER TABLE products ADD COLUMN photo_id     TEXT DEFAULT ''"),
        ("is_featured",    "ALTER TABLE products ADD COLUMN is_featured  INTEGER DEFAULT 0"),
        ("views",          "ALTER TABLE products ADD COLUMN views        INTEGER DEFAULT 0"),
        ("rating",         "ALTER TABLE products ADD COLUMN rating       REAL DEFAULT 0"),
        ("reviews_count",  "ALTER TABLE products ADD COLUMN reviews_count INTEGER DEFAULT 0"),
        ("sort_order",     "ALTER TABLE products ADD COLUMN sort_order   INTEGER DEFAULT 0"),
        ("created_at",     f"ALTER TABLE products ADD COLUMN created_at   TEXT DEFAULT '{datetime.now().isoformat()}'"),
        ("updated_at",     f"ALTER TABLE products ADD COLUMN updated_at   TEXT DEFAULT '{datetime.now().isoformat()}'"),
    ]
    for col_name, alter_sql in products_migrations:
        if col_name not in products_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция products: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция products {col_name}: {e}")

    # Миграция таблицы moneybacks
    c.execute("PRAGMA table_info(moneybacks)")
    mb_cols = {row[1] for row in c.fetchall()}
    mb_migrations = [
        ("order_id",      "ALTER TABLE moneybacks ADD COLUMN order_id     INTEGER DEFAULT NULL"),
        ("admin_note",    "ALTER TABLE moneybacks ADD COLUMN admin_note   TEXT DEFAULT ''"),
        ("processed_at",  "ALTER TABLE moneybacks ADD COLUMN processed_at TEXT DEFAULT NULL"),
        ("processed_by",  "ALTER TABLE moneybacks ADD COLUMN processed_by INTEGER DEFAULT NULL"),
    ]
    for col_name, alter_sql in mb_migrations:
        if col_name not in mb_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция moneybacks: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция moneybacks {col_name}: {e}")

    # Миграция таблицы categories
    c.execute("PRAGMA table_info(categories)")
    cats_cols = {row[1] for row in c.fetchall()}
    cats_migrations = [
        ("emoji",       "ALTER TABLE categories ADD COLUMN emoji       TEXT    DEFAULT '📦'"),
        ("description", "ALTER TABLE categories ADD COLUMN description TEXT    DEFAULT ''"),
        ("sort_order",  "ALTER TABLE categories ADD COLUMN sort_order  INTEGER DEFAULT 0"),
        ("is_active",   "ALTER TABLE categories ADD COLUMN is_active   INTEGER DEFAULT 1"),
        ("created_at",  f"ALTER TABLE categories ADD COLUMN created_at  TEXT    DEFAULT '{datetime.now().isoformat()}'"),
    ]
    for col_name, alter_sql in cats_migrations:
        if col_name not in cats_cols:
            try:
                c.execute(alter_sql)
                logger.info(f"✅ Миграция categories: добавлена колонка {col_name}")
            except Exception as e:
                logger.warning(f"Миграция categories {col_name}: {e}")

    c.execute("SELECT id FROM users WHERE referral_code IS NULL OR referral_code = ''")
    users_without_ref = c.fetchall()
    for row in users_without_ref:
        ref_code = generate_ref_code(row[0])
        c.execute("UPDATE users SET referral_code=? WHERE id=?", (ref_code, row[0]))

    conn.commit()

    indexes = [
        "CREATE INDEX IF NOT EXISTS idx_users_referral     ON users(referral_code)",
        "CREATE INDEX IF NOT EXISTS idx_users_referred     ON users(referred_by)",
        "CREATE INDEX IF NOT EXISTS idx_products_cat       ON products(category_id)",
        "CREATE INDEX IF NOT EXISTS idx_products_active    ON products(is_active)",
        "CREATE INDEX IF NOT EXISTS idx_cart_user          ON cart(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_orders_user        ON orders(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_orders_status      ON orders(status)",
        "CREATE INDEX IF NOT EXISTS idx_order_items_order  ON order_items(order_id)",
        "CREATE INDEX IF NOT EXISTS idx_reviews_product    ON reviews(product_id)",
        "CREATE INDEX IF NOT EXISTS idx_reviews_user       ON reviews(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_favorites_user     ON favorites(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_user       ON support_tickets(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_tickets_status     ON support_tickets(status)",
        "CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id)",
        "CREATE INDEX IF NOT EXISTS idx_logs_user          ON action_logs(user_id)",
    ]
    for idx in indexes:
        c.execute(idx)

    defaults = [
        ("shop_name",           SHOP_NAME),
        ("shop_welcome",        f"Добро пожаловать в {SHOP_NAME}!"),
        ("shop_description",    "Лучший магазин в Telegram"),
        ("shop_is_open",        "1"),
        ("shop_closed_msg",     "Магазин временно закрыт. Скоро вернёмся!"),
        ("min_order_amount",    "0"),
        ("delivery_info",       "Доставка осуществляется в течение 1-3 рабочих дней"),
        ("support_answer_time", "До 24 часов"),
        ("referral_enabled",    "1"),
        ("reviews_moderation",  "1"),
    ]
    now = datetime.now().isoformat()
    for key, val in defaults:
        c.execute(
            "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?,?,?)",
            (key, val, now)
        )

    conn.commit()
    conn.close()
    logger.info("✅ База данных инициализирована успешно")


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           FSM СОСТОЯНИЯ                                     ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

class UserStates(StatesGroup):
    support_subject  = State()
    support_message  = State()
    support_reply    = State()


class AdminStates(StatesGroup):
    add_cat_name    = State()
    add_cat_emoji   = State()
    add_cat_desc    = State()
    edit_cat_name   = State()
    edit_cat_emoji  = State()

    add_prod_category    = State()
    add_prod_name        = State()
    add_prod_desc        = State()
    add_prod_price       = State()
    add_prod_old_price   = State()
    add_prod_stock       = State()
    add_prod_sku         = State()
    add_prod_photo       = State()
    edit_prod_name       = State()
    edit_prod_desc       = State()
    edit_prod_price      = State()
    edit_prod_stock      = State()
    edit_prod_photo      = State()

    add_promo_code       = State()
    add_promo_type       = State()
    add_promo_value      = State()
    add_promo_min_order  = State()
    add_promo_max_uses   = State()
    add_promo_expires    = State()
    add_promo_desc       = State()

    search_user         = State()
    add_balance_amount  = State()
    sub_balance_amount  = State()
    ban_reason          = State()
    user_note           = State()

    ticket_reply        = State()

    broadcast_text      = State()
    broadcast_photo     = State()
    broadcast_confirm   = State()

    review_reply        = State()

    set_welcome_text    = State()
    set_shop_name       = State()
    set_delivery_info   = State()
    set_support_time    = State()
    set_closed_msg      = State()

    moneyback_note      = State()
    order_note          = State()
    edit_prod_field     = State()
    add_prod_keys       = State()
    edit_faq_text       = State()


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                        ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ                              ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

def now_iso() -> str:
    return datetime.now().isoformat()


def format_date(iso_str: Optional[str]) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return iso_str[:16] if iso_str else "—"


def format_price(amount: float) -> str:
    return f"{amount:.2f}{SHOP_SYMBOL}"


def generate_ref_code(user_id: int) -> str:
    base    = f"{user_id}{random.randint(1000, 9999)}"
    hashed  = hashlib.md5(base.encode()).hexdigest()[:8].upper()
    return f"REF{hashed}"


def generate_promo_code(length: int = 8) -> str:
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=length))


def is_admin(user_id: int) -> bool:
    if user_id in ADMIN_IDS:
        return True
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT is_admin FROM users WHERE id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return bool(row and row["is_admin"])


def is_banned(user_id: int) -> bool:
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT is_banned FROM users WHERE id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return bool(row and row["is_banned"])


def get_setting(key: str, default: str = "") -> str:
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = c.fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    conn = get_conn()
    c    = conn.cursor()
    c.execute(
        "INSERT OR REPLACE INTO settings (key, value, updated_at) VALUES (?,?,?)",
        (key, value, now_iso())
    )
    conn.commit()
    conn.close()


def register_user(user: types.User, referred_by_code: Optional[str] = None):
    conn = get_conn()
    c    = conn.cursor()

    c.execute("SELECT id FROM users WHERE id=?", (user.id,))
    existing = c.fetchone()

    if not existing:
        ref_code = generate_ref_code(user.id)

        referrer_id = None
        if referred_by_code:
            c.execute("SELECT id FROM users WHERE referral_code=?", (referred_by_code,))
            ref_row = c.fetchone()
            if ref_row and ref_row["id"] != user.id:
                referrer_id = ref_row["id"]

        c.execute("""
            INSERT INTO users
            (id, username, full_name, referral_code, referred_by, registered_at, last_active)
            VALUES (?,?,?,?,?,?,?)
        """, (
            user.id,
            user.username or "",
            user.full_name or "",
            ref_code,
            referrer_id,
            now_iso(),
            now_iso()
        ))

        if referrer_id:
            bonus = float(get_setting("referral_bonus", str(REFERRAL_BONUS)))
            c.execute("UPDATE users SET balance=balance+?, referral_count=referral_count+1, referral_earned=referral_earned+? WHERE id=?",
                      (bonus, bonus, referrer_id))
            c.execute("""
                INSERT INTO referral_bonuses (referrer_id, referred_id, bonus_type, amount, created_at)
                VALUES (?,?,?,?,?)
            """, (referrer_id, user.id, "registration", bonus, now_iso()))
            c.execute("""
                INSERT INTO notifications (user_id, type, title, text, created_at)
                VALUES (?,?,?,?,?)
            """, (
                referrer_id, "referral",
                "🎉 Новый реферал!",
                f"По вашей ссылке зарегистрировался пользователь. Вам начислено {format_price(bonus)}",
                now_iso()
            ))

        conn.commit()
        logger.info(f"Зарегистрирован новый пользователь: {user.id} (@{user.username})")
    else:
        c.execute("""
            UPDATE users SET username=?, full_name=?, last_active=? WHERE id=?
        """, (user.username or "", user.full_name or "", now_iso(), user.id))
        conn.commit()

    conn.close()


def get_user(user_id: int) -> Optional[sqlite3.Row]:
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row


def log_action(user_id: int, action: str, details: str = ""):
    conn = get_conn()
    c    = conn.cursor()
    c.execute(
        "INSERT INTO action_logs (user_id, action, details, created_at) VALUES (?,?,?,?)",
        (user_id, action, details, now_iso())
    )
    conn.commit()
    conn.close()




def recalc_product_rating(product_id: int):
    """Заглушка — отзывы отключены, рейтинг не пересчитывается."""
    pass

def paginate(items: list, page: int, per_page: int) -> Tuple[list, int, int]:
    total_pages = max(1, (len(items) + per_page - 1) // per_page)
    page        = max(1, min(page, total_pages))
    start       = (page - 1) * per_page
    end         = start + per_page
    return items[start:end], page, total_pages


def truncate(text: str, length: int = 30) -> str:
    return text[:length] + "..." if len(text) > length else text


async def safe_send(chat_id: int, text: str, **kwargs) -> Optional[Message]:
    try:
        return await bot.send_message(chat_id, text, **kwargs)
    except (TelegramForbiddenError, TelegramBadRequest) as e:
        logger.warning(f"Не удалось отправить сообщение {chat_id}: {e}")
        return None


async def notify_admins(text: str, **kwargs):
    for admin_id in ADMIN_IDS:
        await safe_send(admin_id, text, parse_mode="HTML", **kwargs)


async def notify_admin_via_db(text: str):
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT id FROM users WHERE is_admin=1")
    admins = c.fetchall()
    conn.close()

    all_admins = set(ADMIN_IDS) | {row["id"] for row in admins}
    for admin_id in all_admins:
        await safe_send(admin_id, text, parse_mode="HTML")


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                              MIDDLEWARE                                      ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

class AntiSpamMiddleware(BaseMiddleware):
    def __init__(self):
        self.user_timestamps: Dict[int, List[float]] = {}

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if not user:
            return await handler(event, data)

        user_id = user.id

        if is_admin(user_id):
            return await handler(event, data)

        now_ts = time.time()

        if user_id in self.user_timestamps:
            self.user_timestamps[user_id] = [
                t for t in self.user_timestamps[user_id]
                if now_ts - t < SPAM_WINDOW
            ]
        else:
            self.user_timestamps[user_id] = []

        if len(self.user_timestamps[user_id]) >= SPAM_MAX_MESSAGES:
            if isinstance(event, Message):
                await event.answer("⚠️ Вы отправляете сообщения слишком часто. Подождите немного.")
            return

        self.user_timestamps[user_id].append(now_ts)
        return await handler(event, data)


class BanCheckMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if not user:
            return await handler(event, data)

        user_id = user.id

        if user_id in ADMIN_IDS:
            return await handler(event, data)

        if is_banned(user_id):
            conn = get_conn()
            c    = conn.cursor()
            c.execute("SELECT ban_reason FROM users WHERE id=?", (user_id,))
            row = c.fetchone()
            conn.close()
            reason = row["ban_reason"] if row else ""

            ban_text = "🚫 <b>Ваш аккаунт заблокирован</b>\n\n"
            if reason:
                ban_text += f"Причина: {reason}\n\n"
            ban_text += "Если вы считаете это ошибкой, свяжитесь с администрацией."

            if isinstance(event, Message):
                await event.answer(ban_text, parse_mode="HTML")
            elif isinstance(event, CallbackQuery):
                await event.answer("🚫 Ваш аккаунт заблокирован", show_alert=True)
            return

        return await handler(event, data)


dp.message.middleware(AntiSpamMiddleware())
dp.callback_query.middleware(AntiSpamMiddleware())
dp.message.middleware(BanCheckMiddleware())
dp.callback_query.middleware(BanCheckMiddleware())


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           КЛАВИАТУРЫ                                        ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

def kb_main_menu(user_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="Каталог товаров", callback_data="catalog", style="success", icon_custom_emoji_id="5310169226856644648"))
    builder.row(InlineKeyboardButton(text="Наличие и цены",  callback_data="user_stock", style="success"))
    builder.row(
        InlineKeyboardButton(text="Мои заказы",  callback_data="my_orders:1", style="primary"),
        InlineKeyboardButton(text="Профиль",     callback_data="profile", style="primary")
    )
    builder.row(
        InlineKeyboardButton(text="Поддержка",   callback_data="support_menu"),
        InlineKeyboardButton(text="FAQ",          callback_data="faq")
    )
   
    if is_admin(user_id):
        builder.row(InlineKeyboardButton(text="⚡️  Панель администратора", callback_data="admin_panel"))
    return builder.as_markup()


def kb_back_to_menu() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="На главную", callback_data="main_menu"))
    return builder.as_markup()


def kb_back(callback: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="Назад", callback_data=callback))
    return builder.as_markup()


def kb_back_and_menu(back_callback: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="Назад",    callback_data=back_callback),
        InlineKeyboardButton(text="Главная", callback_data="main_menu")
    )
    return builder.as_markup()


def kb_catalog(page: int = 1) -> InlineKeyboardMarkup:
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT id, name, emoji
        FROM categories WHERE is_active=1
        ORDER BY sort_order, name
    """)
    cats = c.fetchall()
    conn.close()

    builder = InlineKeyboardBuilder()
    for cat in cats:
        builder.row(InlineKeyboardButton(
            text=f"{cat['emoji']}  {cat['name']}",
            callback_data=f"cat:{cat['id']}:1"
        ))

    builder.row(
        InlineKeyboardButton(text="Назад",      callback_data="main_menu"),
        InlineKeyboardButton(text="Главная",    callback_data="main_menu")
    )
    return builder.as_markup()


def kb_products(products: list, page: int, total_pages: int, back_callback: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()

    for p in products:
        avail = "🟢" if p["stock"] > 0 else "🔴"
        builder.row(InlineKeyboardButton(
            text=f"{avail}  {truncate(p['name'], 26)}  —  {format_price(p['price'])}",
            callback_data=f"product:{p['id']}"
        ))

    # Навигация только если страниц больше одной
    if total_pages > 1:
        nav_row = []
        if page > 1:
            nav_row.append(InlineKeyboardButton(text="", callback_data=f"{back_callback}:{page-1}"))
        if page < total_pages:
            nav_row.append(InlineKeyboardButton(text="", callback_data=f"{back_callback}:{page+1}"))
        if nav_row:
            builder.row(*nav_row)

    # Кнопка назад — всегда возвращает в каталог
    builder.row(
        InlineKeyboardButton(text="Назад",    callback_data="catalog"),
        InlineKeyboardButton(text="Главная",  callback_data="main_menu")
    )
    return builder.as_markup()


def kb_product(product_id: int, user_id: int, category_id: int, page: int = 1, stock: int = 0) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if stock > 0:
        builder.row(InlineKeyboardButton(
            text="🛒  Купить сейчас",
            callback_data=f"buy_now:{product_id}"
        ))
    builder.row(
        InlineKeyboardButton(text="Назад",    callback_data=f"cat:{category_id}:{page}"),
        InlineKeyboardButton(text="Главная", callback_data="main_menu")
    )
    return builder.as_markup()


def kb_payment(order_id: int, invoice_url: Optional[str] = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if invoice_url:
        builder.row(InlineKeyboardButton(text="Оплатить через CryptoBot", url=invoice_url))
        builder.row(InlineKeyboardButton(text="Проверить оплату", callback_data=f"check_pay:{order_id}"))
    builder.row(InlineKeyboardButton(text="Отменить заказ", callback_data=f"cancel_order:{order_id}"))
    builder.row(InlineKeyboardButton(text="На главную",    callback_data="main_menu"))
    return builder.as_markup()


def kb_order_payment_choice(order_id: int, balance: float, order_total: float) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="CryptoBot", callback_data=f"pay_crypto:{order_id}"))
    if balance >= order_total:
        builder.row(InlineKeyboardButton(
            text=f"💰  Оплатить с баланса  ·  {format_price(balance)}",
            callback_data=f"pay_balance:{order_id}"
        ))
    builder.row(InlineKeyboardButton(text="✕  Отменить", callback_data=f"cancel_order:{order_id}"))
    return builder.as_markup()


def kb_order_detail(order_id: int, status: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if status == "pending":
        builder.row(InlineKeyboardButton(text="Оплатить сейчас",  callback_data=f"order_pay:{order_id}"))
        builder.row(InlineKeyboardButton(text="Отменить заказ",   callback_data=f"cancel_order:{order_id}"))
    builder.row(InlineKeyboardButton(text="К заказам", callback_data="my_orders:1"))
    builder.row(InlineKeyboardButton(text="Главная",   callback_data="main_menu"))
    return builder.as_markup()


def kb_support_menu(user_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="Создать обращение", callback_data="create_ticket"))
    builder.row(InlineKeyboardButton(text="Мои обращения",     callback_data="my_tickets:1"))
    builder.row(InlineKeyboardButton(text="Назад",              callback_data="main_menu"))
    return builder.as_markup()


def kb_ticket(ticket_id: int, status: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if status == "open":
        builder.row(InlineKeyboardButton(text="Написать в тикет",   callback_data=f"ticket_reply:{ticket_id}"))
        builder.row(InlineKeyboardButton(text="Закрыть обращение",   callback_data=f"close_ticket:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="Все обращения", callback_data="my_tickets:1"))
    return builder.as_markup()



def kb_admin_panel() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="Статистика",         callback_data="adm_stats"))
    builder.row(
        InlineKeyboardButton(text="Категории",                  callback_data="adm_cats:1"),
        InlineKeyboardButton(text="Товары",                     callback_data="adm_prods:1")
    )
    builder.row(
        InlineKeyboardButton(text="Пользователи",               callback_data="adm_users:1"),
        InlineKeyboardButton(text="Манибэки",                   callback_data="adm_mbacks:1")
    )
    builder.row(InlineKeyboardButton(text="Поддержка",          callback_data="adm_tickets:1"))
    builder.row(InlineKeyboardButton(text="Рассылка",           callback_data="adm_broadcast"))
    builder.row(InlineKeyboardButton(text="Настройки",         callback_data="adm_settings"))
    builder.row(InlineKeyboardButton(text="На главную",         callback_data="main_menu"))
    return builder.as_markup()


def kb_admin_categories(cats: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in cats:
        status = "✓" if cat["is_active"] else "○"
        builder.row(InlineKeyboardButton(
            text=f"{status}  {cat['emoji']} {cat['name']}",
            callback_data=f"adm_cat_edit:{cat['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_cats:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_cats:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="Добавить категорию", callback_data="adm_add_cat"))
    builder.row(InlineKeyboardButton(text="Назад",               callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_edit_category(cat_id: int, is_active: int) -> InlineKeyboardMarkup:
    toggle_text = "Скрыть" if is_active else "Показать"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="Название",  callback_data=f"adm_cat_name:{cat_id}"),
        InlineKeyboardButton(text="Эмодзи",    callback_data=f"adm_cat_emoji:{cat_id}")
    )
    builder.row(InlineKeyboardButton(text=toggle_text,  callback_data=f"adm_cat_toggle:{cat_id}"))
    builder.row(InlineKeyboardButton(text="Удалить", callback_data=f"adm_cat_del:{cat_id}"))
    builder.row(InlineKeyboardButton(text="Назад",   callback_data="adm_cats:1"))
    return builder.as_markup()


def kb_admin_products(prods: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in prods:
        status = "●" if p["is_active"] else "○"
        builder.row(InlineKeyboardButton(
            text=f"{status}  {truncate(p['name'], 20)}  ·  {format_price(p['price'])}  ·  {p['stock']} шт",
            callback_data=f"adm_prod_edit:{p['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_prods:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_prods:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="Добавить товар", callback_data="adm_add_prod_start"))
    builder.row(InlineKeyboardButton(text="Назад",            callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_edit_product(prod_id: int, is_active: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="Название",   callback_data=f"adm_pedit_name:{prod_id}"),
        InlineKeyboardButton(text="Описание",   callback_data=f"adm_pedit_desc:{prod_id}")
    )
    builder.row(
        InlineKeyboardButton(text="Цена",       callback_data=f"adm_pedit_price:{prod_id}"),
        InlineKeyboardButton(text="Ключи",      callback_data=f"adm_prod_keys:{prod_id}")
    )
    builder.row(
        InlineKeyboardButton(text="Фото",       callback_data=f"adm_pedit_photo:{prod_id}"),
        InlineKeyboardButton(text="Удалить",    callback_data=f"adm_prod_del:{prod_id}")
    )
    builder.row(InlineKeyboardButton(text="Назад", callback_data="adm_prods:1"))
    return builder.as_markup()


def kb_admin_users(users: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for u in users:
        ban_icon   = "🚫" if u["is_banned"] else "●"
        admin_icon = "  ⚡" if u["is_admin"] or u["id"] in ADMIN_IDS else ""
        builder.row(InlineKeyboardButton(
            text=f"{ban_icon}{admin_icon}  {u['full_name'] or u['username'] or str(u['id'])}  ·  {format_price(u['total_spent'])}",
            callback_data=f"adm_user:{u['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_users:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_users:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="Найти пользователя", callback_data="adm_search_user"))
    builder.row(InlineKeyboardButton(text="Назад",               callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_user_actions(target_id: int, is_banned: int, is_admin_user: int) -> InlineKeyboardMarkup:
    ban_text   = "◎  Разбанить" if is_banned   else "🚫  Забанить"
    admin_text = "✕  Снять админа" if is_admin_user else "⚡  Назначить админом"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="＋  Начислить баланс", callback_data=f"adm_add_bal:{target_id}"),
        InlineKeyboardButton(text="－  Списать баланс",   callback_data=f"adm_sub_bal:{target_id}")
    )
    builder.row(InlineKeyboardButton(text=ban_text,   callback_data=f"adm_toggle_ban:{target_id}"))
    builder.row(InlineKeyboardButton(text=admin_text, callback_data=f"adm_toggle_admin:{target_id}"))
    builder.row(InlineKeyboardButton(text="Заказы пользователя",    callback_data=f"adm_user_orders:{target_id}:1"))
    builder.row(InlineKeyboardButton(text="Написать пользователю",  callback_data=f"adm_msg_user:{target_id}"))
    builder.row(InlineKeyboardButton(text="Заметка",                callback_data=f"adm_user_note:{target_id}"))
    builder.row(InlineKeyboardButton(text="Назад",                   callback_data="adm_users:1"))
    return builder.as_markup()


def kb_admin_orders(orders: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    status_icons = {
        "pending":   "⏳",
        "paid":      "✓",
        "completed": "📦",
        "cancelled": "✕",
        "refunded":  "↩"
    }
    for o in orders:
        icon  = status_icons.get(o["status"], "?")
        date  = o["created_at"][:10] if o["created_at"] else "—"
        builder.row(InlineKeyboardButton(
            text=f"{icon}  №{o['id']}  ·  {format_price(o['total_price'])}  ·  {date}",
            callback_data=f"adm_order:{o['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_orders:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_orders:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="Назад", callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_order_actions(order_id: int, status: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if status == "paid":
        builder.row(InlineKeyboardButton(text="Отметить выполненным",  callback_data=f"adm_order_done:{order_id}"))
    if status in ("pending", "paid"):
        builder.row(InlineKeyboardButton(text="Отменить заказ",         callback_data=f"adm_order_cancel:{order_id}"))
    if status == "paid":
        builder.row(InlineKeyboardButton(text="Оформить возврат",       callback_data=f"adm_order_refund:{order_id}"))
    builder.row(InlineKeyboardButton(text="Добавить заметку",           callback_data=f"adm_order_note:{order_id}"))
    builder.row(InlineKeyboardButton(text="Назад",                       callback_data="adm_orders:1"))
    return builder.as_markup()


def kb_admin_moneybacks(mbs: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    status_icons = {"pending": "⏳", "approved": "✓", "rejected": "✕"}
    for m in mbs:
        icon = status_icons.get(m["status"], "?")
        builder.row(InlineKeyboardButton(
            text=f"{icon}  №{m['id']}  ·  {format_price(m['amount'])}  ·  {m['created_at'][:10]}",
            callback_data=f"adm_mback:{m['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_mbacks:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_mbacks:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="Назад", callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_promos(promos: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in promos:
        active_icon = "●" if p["is_active"] else "○"
        builder.row(InlineKeyboardButton(
            text=f"{active_icon}  {p['code']}  ·  {p['used_count']}/{p['max_uses']}",
            callback_data=f"adm_promo_edit:{p['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_promos:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_promos:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="＋  Создать промокод", callback_data="adm_add_promo"))
    builder.row(InlineKeyboardButton(text="🔴  Назад",              callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_tickets(tickets: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    status_icons = {"open": "🟢", "closed": "⚫", "answered": "🔵"}
    for t in tickets:
        icon = status_icons.get(t["status"], "⚪")
        builder.row(InlineKeyboardButton(
            text=f"{icon}  №{t['id']}  ·  {truncate(t['subject'], 18)}  ·  {t['created_at'][:10]}",
            callback_data=f"adm_ticket:{t['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_tickets:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_tickets:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="🔴  Назад", callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_ticket_actions(ticket_id: int, status: str, user_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if status != "closed":
        builder.row(InlineKeyboardButton(text="✉️  Ответить",          callback_data=f"adm_ticket_reply:{ticket_id}"))
        builder.row(InlineKeyboardButton(text="✓  Закрыть тикет",      callback_data=f"adm_ticket_close:{ticket_id}"))
    builder.row(InlineKeyboardButton(text="👤  Профиль пользователя",  callback_data=f"adm_user:{user_id}"))
    builder.row(InlineKeyboardButton(text="🔴  Назад",                  callback_data="adm_tickets:1"))
    return builder.as_markup()


def kb_admin_reviews(reviews: list, page: int, total_pages: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for r in reviews:
        approve_icon = "✓" if r["is_approved"] else "⏳"
        stars = "★" * r['rating'] + "☆" * (5 - r['rating'])
        builder.row(InlineKeyboardButton(
            text=f"{approve_icon}  {stars}  ·  №{r['id']}",
            callback_data=f"adm_review:{r['id']}"
        ))
    nav = []
    if page > 1:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm_reviews:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"  {page} / {total_pages}  ", callback_data="noop"))
    if page < total_pages:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm_reviews:{page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="🔴  Назад", callback_data="admin_panel"))
    return builder.as_markup()


def kb_admin_settings() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    is_open = get_setting("shop_is_open", "1") == "1"
    shop_toggle = "◉  Закрыть магазин" if is_open else "◎  Открыть магазин"
    reviews_mod = get_setting("reviews_moderation", "1") == "1"
    rev_toggle  = "🔕  Откл. модерацию отзывов" if reviews_mod else "🔔  Вкл. модерацию отзывов"
    ref_enabled = get_setting("referral_enabled", "1") == "1"
    ref_toggle  = "🔕  Откл. рефералы" if ref_enabled else "🔔  Вкл. рефералы"
    builder.row(InlineKeyboardButton(text=shop_toggle,                            callback_data="adm_toggle_shop"))
    builder.row(InlineKeyboardButton(text="✏️  Приветственное сообщение",         callback_data="adm_set_welcome"))
    builder.row(InlineKeyboardButton(text="✏️  Название магазина",                callback_data="adm_set_name"))
    builder.row(InlineKeyboardButton(text="✏️  Инфо о доставке",                  callback_data="adm_set_delivery"))
    builder.row(InlineKeyboardButton(text="✏️  Время ответа поддержки",           callback_data="adm_set_support_time"))
    builder.row(InlineKeyboardButton(text="✏️  Сообщение при закрытии",           callback_data="adm_set_closed"))
    builder.row(InlineKeyboardButton(text=rev_toggle,                             callback_data="adm_toggle_reviews_mod"))
    builder.row(InlineKeyboardButton(text=ref_toggle,                             callback_data="adm_toggle_referral"))
    builder.row(InlineKeyboardButton(text="📤  Экспорт пользователей CSV",        callback_data="adm_export_users"))
    builder.row(InlineKeyboardButton(text="📤  Экспорт заказов CSV",              callback_data="adm_export_orders"))
    builder.row(InlineKeyboardButton(text="🔴  Назад",                             callback_data="admin_panel"))
    return builder.as_markup()


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                         CryptoPay API                                       ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

async def crypto_create_invoice(amount: float, description: str, payload: str) -> Optional[Dict]:
    try:
        async with aiohttp.ClientSession() as session:
            headers = {"Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN}
            bot_info = await bot.get_me()
            data = {
                "asset":        SHOP_CURRENCY,
                "amount":       str(round(amount, 2)),
                "description":  description,
                "payload":      payload,
                "paid_btn_name":"openBot",
                "paid_btn_url": f"https://t.me/{bot_info.username}",
                "allow_comments": False,
                "allow_anonymous": False
            }
            async with session.post(
                f"{CRYPTO_PAY_API}/createInvoice",
                headers=headers,
                json=data,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                result = await resp.json()
                if result.get("ok"):
                    return result.get("result", {})
                else:
                    logger.error(f"CryptoPay error: {result}")
                    return None
    except Exception as e:
        logger.error(f"CryptoPay create invoice error: {e}")
        return None


async def crypto_check_invoice(invoice_id: str) -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            headers = {"Crypto-Pay-API-Token": CRYPTO_BOT_TOKEN}
            params  = {"invoice_ids": invoice_id}
            async with session.get(
                f"{CRYPTO_PAY_API}/getInvoices",
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                result = await resp.json()
                items  = result.get("result", {}).get("items", [])
                if items:
                    return items[0].get("status") == "paid"
    except Exception as e:
        logger.error(f"CryptoPay check invoice error: {e}")
    return False


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                       ТЕКСТОВЫЕ БЛОКИ (UI)                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

def text_main_menu(user: types.User) -> str:
    shop_name = get_setting("shop_name", SHOP_NAME)
    return (
        f"<b>{shop_name}</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"Привет, <b>{user.first_name}</b> 👋\n\n"
        f"Здесь вы найдёте всё необходимое.\n"
        f"Выберите раздел ниже 👇"
    )


def text_product(p: sqlite3.Row) -> str:
    discount_text = ""
    if p["old_price"] and p["old_price"] > p["price"]:
        discount_pct  = int((1 - p["price"] / p["old_price"]) * 100)
        discount_text = f"\n<s>{format_price(p['old_price'])}</s>  <b>скидка −{discount_pct}%</b>"

    cat_name = ""
    try:
        cat_name = p['cat_name']
    except (IndexError, KeyError):
        cat_name = "—"

    avail_dot  = "🟢" if p["stock"] > 0 else "🔴"
    avail_text = "<b>В наличии</b>" if p["stock"] > 0 else "<b>Нет в наличии</b>"

    return (
        f"╔══ <b>{p['name']}</b>\n"
        f"╚══ {avail_dot} {avail_text}\n\n"
        f"<i>{p['description'] or 'Описание не указано'}</i>\n\n"
        f"<code>─────────────────────</code>\n"
        f"📂  Категория: <i>{cat_name}</i>\n"
        f"💵  Цена: <b>{format_price(p['price'])}</b>{discount_text}"
    )



def text_order_detail(order: sqlite3.Row, items: List[sqlite3.Row]) -> str:
    status_labels = {
        "pending":   "⏳  Ожидает оплаты",
        "paid":      "✅  Оплачен",
        "completed": "📦  Выполнен",
        "cancelled": "❌  Отменён",
        "refunded":  "💸  Возврат"
    }
    pay_labels = {
        "crypto":  "💎 Криптовалюта",
        "balance": "💰 Внутренний баланс",
    }
    status_text = status_labels.get(order["status"], order["status"])
    pay_text    = pay_labels.get(order["payment_method"], order["payment_method"])

    lines = [
        f"<b>🧾 Заказ №{order['id']}</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"📅  Дата: {format_date(order['created_at'])}\n"
        f"📌  Статус: {status_text}\n\n"
        f"<b>🛒 Состав заказа:</b>"
    ]

    for item in items:
        lines.append(f"  ▪️ {item['product_name']}  ×{item['quantity']}  —  {format_price(item['price'] * item['quantity'])}")

    lines.append(f"\n<code>─────────────────────</code>")
    lines.append(f"💵  Итого: <b>{format_price(order['total_price'])}</b>")
    lines.append(f"💳  Способ оплаты: {pay_text}")

    if order["paid_at"]:
        lines.append(f"✅  Оплачен: {format_date(order['paid_at'])}")
    if order["admin_note"]:
        lines.append(f"\n📝  <i>Примечание: {order['admin_note']}</i>")

    return "\n".join(lines)


def text_profile(user_id: int) -> str:
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (user_id,))
    u = c.fetchone()
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE user_id=? AND status='paid'", (user_id,))
    paid_orders = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE user_id=? AND status='pending'", (user_id,))
    pending_orders = c.fetchone()["cnt"]
    conn.close()

    if not u:
        return "Профиль не найден"

    reg_date = format_date(u["registered_at"])
    ref_link = f"{BOT_URL}?start=ref_{u['referral_code']}" if u.get("referral_code") else "—"

    return (
        f"╔══ 👤 <b>Мой профиль</b>\n"
        f"╠══ <b>{u['full_name'] or 'Имя не указано'}</b>\n"
        f"╠══ 🆔  <code>{u['id']}</code>\n"
        f"╚══ 🔗  {('@' + u['username']) if u['username'] else 'нет username'}\n\n"
        f"<code>─────────────────────</code>\n"
        f"📦  Оплаченных заказов:  <b>{paid_orders}</b>\n"
        f"⏳  Ожидают оплаты:      <b>{pending_orders}</b>\n\n"
        f"<code>─────────────────────</code>\n"
        f"📅  Зарегистрирован: {reg_date}\n"
        f"🔗  Реф. ссылка: <code>{ref_link}</code>"
    )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                     ОБРАБОТЧИКИ — СТАРТ И ГЛАВНОЕ МЕНЮ                      ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()

    register_user(message.from_user)
    log_action(message.from_user.id, "start", "")

    if get_setting("shop_is_open", "1") == "0" and not is_admin(message.from_user.id):
        closed_msg = get_setting("shop_closed_msg", "Магазин временно закрыт.")
        await message.answer(f"🔒 {closed_msg}", parse_mode="HTML")
        return

    await message.answer(
        text_main_menu(message.from_user),
        parse_mode="HTML",
        reply_markup=kb_main_menu(message.from_user.id)
    )


@dp.message(Command("menu"))
async def cmd_menu(message: types.Message, state: FSMContext):
    await state.clear()
    register_user(message.from_user)
    await message.answer(
        text_main_menu(message.from_user),
        parse_mode="HTML",
        reply_markup=kb_main_menu(message.from_user.id)
    )


@dp.callback_query(F.data == "main_menu")
async def cb_main_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await cb.message.edit_text(
            text_main_menu(cb.from_user),
            parse_mode="HTML",
            reply_markup=kb_main_menu(cb.from_user.id)
        )
    except TelegramBadRequest:
        await cb.message.answer(
            text_main_menu(cb.from_user),
            parse_mode="HTML",
            reply_markup=kb_main_menu(cb.from_user.id)
        )


@dp.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery):
    await cb.answer()


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                              FAQ                                             ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

FAQ_TEXT = """❓ <b>Часто задаваемые вопросы</b>
<code>─────────────────────</code>

<b>1. Можно ли вывести баланс?</b>
Нет. Мы не выводим средства с баланса.

<b>2. Как выдаются замены?</b>
Замены предоставляются либо на баланс, либо логом. Чеками — не выдаём.

<b>3. Какая гарантия на замены?</b>
• Если номера нет в пуле — 12 часов с момента покупки.
• Если аккаунт с ТОТР, стандарт, уч. зп. или невалид пасс — гарантия 24 часа.
• Гарантия на ад строки есть в случае невалид пасс, сз, снился — в течение 24 часов.
• Возврат рабочего товара невозможен.

<b>4. Важные условия</b>
• Мы оставляем за собой право отказать в замене без указания причин.
• Спам, флуд, оскорбления, обман в тех. поддержке = отказ в замене и возможное ограничение доступа к боту.
• Администрация может изменять правила без предупреждения.

<b>5. Соглашение</b>
Покупка = вы знаете, что делаете. Обучение не входит в услугу.
Незнание правил не освобождает от их выполнения.
Используя бота, вы автоматически соглашаетесь с данными правилами."""


@dp.callback_query(F.data == "faq")
async def cb_faq(cb: CallbackQuery):
    await cb.message.edit_text(
        FAQ_TEXT,
        parse_mode="HTML",
        reply_markup=kb_back_to_menu()
    )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                           КАТАЛОГ ТОВАРОВ                                   ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@dp.callback_query(F.data == "catalog")
async def cb_catalog(cb: CallbackQuery):
    await cb.message.edit_text(
        "<b>Каталог</b>\n"
        "<code>─────────────────────</code>\n\n"
        "Выберите категорию 👇",
        parse_mode="HTML",
        reply_markup=kb_catalog()
    )


@dp.callback_query(F.data == "user_stock")
async def cb_user_stock(cb: CallbackQuery):
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.name, p.price, p.stock,
               cat.name as cat_name, cat.emoji as cat_emoji
        FROM products p
        JOIN categories cat ON p.category_id = cat.id
        WHERE p.is_active = 1
        ORDER BY cat.sort_order, cat.name, p.name
    """)
    products = c.fetchall()
    conn.close()

    if not products:
        await cb.message.edit_text(
            "<b>Наличие товаров</b>\n"
            "<code>─────────────────────</code>\n\n"
            "Товаров пока нет 😔",
            parse_mode="HTML",
            reply_markup=kb_back_to_menu()
        )
        return

    lines = [
        "<b>📋 Наличие и цены</b>\n"
        "<code>─────────────────────</code>\n"
        "<i>🟢 — в наличии   🔴 — нет в наличии</i>\n"
    ]

    current_cat = None
    for p in products:
        cat_label = f"{p['cat_emoji']}  {p['cat_name']}"
        if cat_label != current_cat:
            current_cat = cat_label
            lines.append(f"\n<b>{cat_label}</b>")

        dot   = "🟢" if p["stock"] > 0 else "🔴"
        stock = f"{p['stock']} шт." if p["stock"] > 0 else "нет"
        lines.append(
            f"  {dot}  <b>{p['name']}</b>\n"
            f"       💵 {format_price(p['price'])}   ·   📦 {stock}"
        )

    lines.append("\n<code>─────────────────────</code>")
    lines.append("📌 <i>Для покупки перейдите в Каталог товаров</i>")

    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "\n\n<i>...список обрезан</i>"

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🛍️  Перейти в каталог", callback_data="catalog"))
    builder.row(InlineKeyboardButton(text="🏠  Главная", callback_data="main_menu"))

    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("cat:"))
async def cb_category(cb: CallbackQuery):
    parts  = cb.data.split(":")
    cat_id = int(parts[1])
    page   = int(parts[2]) if len(parts) > 2 else 1

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT id, name, emoji, description FROM categories WHERE id=? AND is_active=1", (cat_id,))
    cat = c.fetchone()

    if not cat:
        await cb.answer("Категория не найдена", show_alert=True)
        conn.close()
        return

    c.execute("""
        SELECT id, name, price, old_price, stock, rating, reviews_count, is_featured
        FROM products WHERE category_id=? AND is_active=1
        ORDER BY is_featured DESC, sort_order, name
    """, (cat_id,))
    all_prods = c.fetchall()
    conn.close()

    if not all_prods:
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="◀️ Назад к каталогу", callback_data="catalog"))
        await cb.message.edit_text(
            f"📭 В категории <b>{cat['emoji']} {cat['name']}</b> пока нет товаров",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        return

    prods, cur_page, total_pages = paginate(all_prods, page, ITEMS_PER_PAGE)

    text = (
        f"<b>{cat['emoji']}  {cat['name']}</b>\n"
        f"<code>─────────────────────</code>\n\n"
    )
    if cat["description"]:
        text += f"{cat['description']}\n\n"
    text += "Выберите товар 👇"

    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=kb_products(prods, cur_page, total_pages, f"cat:{cat_id}")
    )


@dp.callback_query(F.data.startswith("featured:"))
async def cb_featured(cb: CallbackQuery):
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.id, p.name, p.price, p.old_price, p.stock, p.rating, p.reviews_count, p.is_featured, p.category_id
        FROM products p WHERE p.is_featured=1 AND p.is_active=1
        ORDER BY p.rating DESC, p.views DESC
    """)
    all_prods = c.fetchall()
    conn.close()

    if not all_prods:
        await cb.message.edit_text("📭 Хитов продаж пока нет", reply_markup=kb_back("catalog"))
        return

    prods, cur_page, total_pages = paginate(all_prods, page, ITEMS_PER_PAGE)

    await cb.message.edit_text(
        f"<b>🔥  Хиты продаж</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"Стр. {cur_page}/{total_pages}",
        parse_mode="HTML",
        reply_markup=kb_products(prods, cur_page, total_pages, "featured")
    )


@dp.callback_query(F.data.startswith("new_products:"))
async def cb_new_products(cb: CallbackQuery):
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT id, name, price, old_price, stock, rating, reviews_count, is_featured, category_id
        FROM products WHERE is_active=1
        ORDER BY created_at DESC
        LIMIT 50
    """)
    all_prods = c.fetchall()
    conn.close()

    prods, cur_page, total_pages = paginate(all_prods, page, ITEMS_PER_PAGE)

    await cb.message.edit_text(
        f"<b>✨  Новинки</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"Стр. {cur_page}/{total_pages}",
        parse_mode="HTML",
        reply_markup=kb_products(prods, cur_page, total_pages, "new_products")
    )


@dp.callback_query(F.data.startswith("product:"))
async def cb_product(cb: CallbackQuery):
    prod_id = int(cb.data.split(":")[1])

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.*, cat.name as cat_name, cat.id as cat_id
        FROM products p
        JOIN categories cat ON p.category_id = cat.id
        WHERE p.id=?
    """, (prod_id,))
    p = c.fetchone()

    if not p:
        await cb.answer("Товар не найден", show_alert=True)
        conn.close()
        return

    c.execute("UPDATE products SET views=views+1 WHERE id=?", (prod_id,))
    c.execute("SELECT id FROM cart WHERE user_id=? AND product_id=?", (cb.from_user.id, prod_id))
    in_cart = bool(c.fetchone())

    conn.commit()
    conn.close()

    photo_id = p["photo_id"]
    caption  = text_product(p)
    markup   = kb_product(prod_id, cb.from_user.id, p["cat_id"], stock=p["stock"])

    if photo_id:
        try:
            await cb.message.delete()
            await cb.message.answer_photo(
                photo=photo_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=markup
            )
        except Exception:
            await cb.message.edit_text(caption, parse_mode="HTML", reply_markup=markup)
    else:
        try:
            await cb.message.edit_text(caption, parse_mode="HTML", reply_markup=markup)
        except TelegramBadRequest:
            await cb.message.answer(caption, parse_mode="HTML", reply_markup=markup)


# ─── БЫСТРАЯ ПОКУПКА ──────────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("buy_now:"))
async def cb_buy_now(cb: CallbackQuery):
    prod_id = int(cb.data.split(":")[1])
    user_id = cb.from_user.id

    register_user(cb.from_user)

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM products WHERE id=? AND is_active=1", (prod_id,))
    p = c.fetchone()

    if not p:
        await cb.answer("❌ Товар не найден", show_alert=True)
        conn.close()
        return

    if p["stock"] <= 0:
        await cb.answer("❌ Товара нет в наличии", show_alert=True)
        conn.close()
        return

    # Создаём заказ
    c.execute("""
        INSERT INTO orders (user_id, total_price, status, payment_method, created_at)
        VALUES (?,?,'pending','crypto',?)
    """, (user_id, p["price"], now_iso()))
    order_id = c.lastrowid

    c.execute("""
        INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
        VALUES (?,?,?,1,?)
    """, (order_id, prod_id, p["name"], p["price"]))

    conn.commit()

    # Получаем баланс пользователя
    c.execute("SELECT balance FROM users WHERE id=?", (user_id,))
    u = c.fetchone()
    conn.close()

    balance = u["balance"] if u else 0.0

    await cb.message.edit_text(
        f"🛒 <b>Оформление заказа</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"📦 Товар: <b>{p['name']}</b>\n"
        f"💵 Сумма: <b>{format_price(p['price'])}</b>\n\n"
        "Выберите способ оплаты 👇",
        parse_mode="HTML",
        reply_markup=kb_order_payment_choice(order_id, balance, p["price"])
    )

    if NOTIFY_NEW_ORDER:
        await notify_admins(
            f"🛒 <b>Новый заказ #{order_id}</b>\n\n"
            f"👤 {cb.from_user.full_name} (@{cb.from_user.username or '—'})\n"
            f"🆔 ID: {user_id}\n"
            f"📦 Товар: {p['name']}\n"
            f"💵 Сумма: {format_price(p['price'])}"
        )
    log_action(user_id, "buy_now", f"product={prod_id}, order={order_id}")


async def deliver_digital_keys(order_id: int, user_id: int):
    """Выдаёт цифровые ключи пользователю по заказу."""
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = c.fetchall()

    all_keys = []
    for item in items:
        for _ in range(item["quantity"]):
            c.execute("""
                SELECT id, key_value FROM product_keys
                WHERE product_id=? AND is_used=0
                LIMIT 1
            """, (item["product_id"],))
            key_row = c.fetchone()
            if key_row:
                c.execute("UPDATE product_keys SET is_used=1, order_id=?, used_at=? WHERE id=?",
                          (order_id, now_iso(), key_row["id"]))
                all_keys.append((item["product_name"], key_row["key_value"]))

    # Обновить stock
    for item in items:
        c.execute("SELECT COUNT(*) as cnt FROM product_keys WHERE product_id=? AND is_used=0",
                  (item["product_id"],))
        free = c.fetchone()["cnt"]
        c.execute("UPDATE products SET stock=? WHERE id=?", (free, item["product_id"]))

    conn.commit()
    conn.close()

    if all_keys:
        key_text = f"🔑 <b>Ваш цифровой товар по заказу #{order_id}</b>\n\n"
        for prod_name, key_val in all_keys:
            key_text += f"📦 <b>{prod_name}</b>\n<code>{key_val}</code>\n\n"
        key_text += "Спасибо за покупку! 🎉"
        await safe_send(user_id, key_text, parse_mode="HTML")
    return all_keys


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                          МОИ ЗАКАЗЫ                                         ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@dp.callback_query(F.data.startswith("my_orders:"))
async def cb_my_orders(cb: CallbackQuery):
    page    = int(cb.data.split(":")[1])
    user_id = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT id, total_price, status, created_at, payment_method
        FROM orders WHERE user_id=?
        ORDER BY id DESC
    """, (user_id,))
    all_orders = c.fetchall()
    conn.close()

    if not all_orders:
        await cb.message.edit_text(
            "📭 <b>У вас ещё нет заказов</b>\n\nПерейдите в каталог и сделайте первый заказ!",
            parse_mode="HTML",
            reply_markup=kb_back_to_menu()
        )
        return

    orders, cur_page, total_pages = paginate(all_orders, page, ORDERS_PER_PAGE)

    status_icons = {
        "pending":   "⏳",
        "paid":      "✅",
        "completed": "📦",
        "cancelled": "❌",
        "refunded":  "💸"
    }

    status_labels = {
        "pending":   "Ожидает оплаты",
        "paid":      "Оплачен",
        "completed": "Выполнен",
        "cancelled": "Отменён",
        "refunded":  "Возврат"
    }

    builder = InlineKeyboardBuilder()
    for o in orders:
        icon = status_icons.get(o["status"], "❓")
        date = o["created_at"][:10] if o["created_at"] else "—"
        status_lbl = status_labels.get(o["status"], o["status"])
        builder.row(InlineKeyboardButton(
            text=f"{icon} #{o['id']}  ·  {format_price(o['total_price'])}  ·  {date}",
            callback_data=f"order_detail:{o['id']}"
        ))

    # Навигация только если больше одной страницы
    if total_pages > 1:
        nav = []
        if cur_page > 1:
            nav.append(InlineKeyboardButton(text="◀️", callback_data=f"my_orders:{cur_page-1}"))
        if cur_page < total_pages:
            nav.append(InlineKeyboardButton(text="▶️", callback_data=f"my_orders:{cur_page+1}"))
        if nav:
            builder.row(*nav)

    builder.row(InlineKeyboardButton(text="🔙  Назад", callback_data="main_menu"))

    await cb.message.edit_text(
        f"<b>📦 Мои заказы</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"Всего заказов: <b>{len(all_orders)}</b>",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("order_detail:"))
async def cb_order_detail(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, user_id))
    order = c.fetchone()

    if not order:
        await cb.answer("❌ Заказ не найден", show_alert=True)
        conn.close()
        return

    c.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = c.fetchall()
    conn.close()

    await cb.message.edit_text(
        text_order_detail(order, items),
        parse_mode="HTML",
        reply_markup=kb_order_detail(order_id, order["status"])
    )


@dp.callback_query(F.data.startswith("order_pay:"))
async def cb_order_pay(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND status='pending'", (order_id, user_id))
    order = c.fetchone()
    c.execute("SELECT balance FROM users WHERE id=?", (user_id,))
    u = c.fetchone()
    conn.close()

    if not order:
        await cb.answer("❌ Заказ не найден или уже оплачен", show_alert=True)
        return

    balance = u["balance"] if u else 0
    await cb.message.edit_text(
        f"💳 <b>Оплата заказа #{order_id}</b>\n\n"
        f"💰 Сумма: <b>{format_price(order['total_price'])}</b>\n\n"
        "Выберите способ оплаты:",
        parse_mode="HTML",
        reply_markup=kb_order_payment_choice(order_id, balance, order["total_price"])
    )


@dp.callback_query(F.data.startswith("pay_balance:"))
async def cb_pay_balance(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND status='pending'", (order_id, user_id))
    order = c.fetchone()
    c.execute("SELECT balance FROM users WHERE id=?", (user_id,))
    u = c.fetchone()
    conn.close()

    if not order:
        await cb.answer("❌ Заказ не найден", show_alert=True)
        return

    balance = u["balance"] if u else 0
    if balance < order["total_price"]:
        await cb.answer("❌ Недостаточно средств на балансе", show_alert=True)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        UPDATE orders SET status='paid', payment_method='balance', paid_at=? WHERE id=?
    """, (now_iso(), order_id))
    c.execute("UPDATE users SET balance=balance-?, total_spent=total_spent+?, total_orders=total_orders+1 WHERE id=?",
              (order["total_price"], order["total_price"], user_id))
    conn.commit()
    conn.close()

    await cb.answer("✅ Оплачено с баланса!")
    await cb.message.edit_text(
        f"✅ <b>Заказ #{order_id} оплачен!</b>\n\n"
        f"💰 Списано: <b>{format_price(order['total_price'])}</b>\n\n"
        "🔑 Ваши ключи будут отправлены следующим сообщением...",
        parse_mode="HTML",
        reply_markup=kb_back_to_menu()
    )
    await deliver_digital_keys(order_id, user_id)
    log_action(user_id, "pay_balance", f"order={order_id}")


@dp.callback_query(F.data.startswith("pay_crypto:"))
async def cb_pay_crypto(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND status='pending'", (order_id, user_id))
    order = c.fetchone()
    conn.close()

    if not order:
        await cb.answer("❌ Заказ не найден", show_alert=True)
        return

    invoice = await crypto_create_invoice(
        order["total_price"],
        f"Заказ #{order_id} — {SHOP_NAME}",
        str(order_id)
    )

    if not invoice:
        await cb.answer("❌ Ошибка создания счёта. Попробуйте позже.", show_alert=True)
        return

    invoice_url = invoice.get("pay_url") or invoice.get("bot_invoice_url", "")
    invoice_id  = str(invoice.get("invoice_id", ""))

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE orders SET invoice_id=? WHERE id=?", (invoice_id, order_id))
    conn.commit()
    conn.close()

    await cb.message.edit_text(
        f"💳 <b>Оплата заказа #{order_id}</b>\n\n"
        f"💰 Сумма: <b>{format_price(order['total_price'])} {SHOP_CURRENCY}</b>\n\n"
        "Нажмите кнопку ниже для оплаты через CryptoPay:",
        parse_mode="HTML",
        reply_markup=kb_payment(order_id, invoice_url)
    )


@dp.callback_query(F.data.startswith("check_pay:"))
async def cb_check_pay(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, user_id))
    order = c.fetchone()
    conn.close()

    if not order:
        await cb.answer("❌ Заказ не найден", show_alert=True)
        return

    if order["status"] == "paid":
        await cb.answer("✅ Уже оплачен!", show_alert=True)
        return

    if not order["invoice_id"]:
        await cb.answer("❌ Счёт не найден", show_alert=True)
        return

    paid = await crypto_check_invoice(order["invoice_id"])
    if not paid:
        await cb.answer("⏳ Оплата ещё не поступила", show_alert=True)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE orders SET status='paid', payment_method='crypto', paid_at=? WHERE id=? AND status='pending'",
              (now_iso(), order_id))
    c.execute("UPDATE users SET total_spent=total_spent+?, total_orders=total_orders+1 WHERE id=?",
              (order["total_price"], user_id))
    conn.commit()
    conn.close()

    await cb.answer("✅ Оплата подтверждена!")
    await cb.message.edit_text(
        f"✅ <b>Заказ #{order_id} оплачен!</b>\n\n"
        "🔑 Ваши ключи будут отправлены следующим сообщением...",
        parse_mode="HTML",
        reply_markup=kb_back_to_menu()
    )
    await deliver_digital_keys(order_id, user_id)
    log_action(user_id, "check_pay_success", f"order={order_id}")


@dp.callback_query(F.data.startswith("cancel_order:"))
async def cb_cancel_order(cb: CallbackQuery):
    order_id = int(cb.data.split(":")[1])
    user_id  = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND status='pending'", (order_id, user_id))
    order = c.fetchone()
    conn.close()

    if not order:
        await cb.answer("❌ Нельзя отменить этот заказ", show_alert=True)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE orders SET status='cancelled', cancelled_at=? WHERE id=?", (now_iso(), order_id))
    conn.commit()
    conn.close()

    await cb.answer("✅ Заказ отменён")
    await cb.message.edit_text(
        f"❌ <b>Заказ #{order_id} отменён</b>",
        parse_mode="HTML",
        reply_markup=kb_back_to_menu()
    )



@dp.callback_query(F.data == "profile")
async def cb_profile(cb: CallbackQuery):
    register_user(cb.from_user)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔔 Настройки уведомлений", callback_data="notif_settings"))
    builder.row(InlineKeyboardButton(text="📋 Мои уведомления",       callback_data="my_notifications:1"))
    builder.row(InlineKeyboardButton(text="🔴 Главное меню",          callback_data="main_menu"))

    await cb.message.edit_text(
        text_profile(cb.from_user.id),
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data == "notif_settings")
async def cb_notif_settings(cb: CallbackQuery):
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT notify_orders, notify_promos, notify_news FROM users WHERE id=?",
              (cb.from_user.id,))
    u = c.fetchone()
    conn.close()

    if not u:
        await cb.answer("Ошибка", show_alert=True)
        return

    def check(val):
        return "✅" if val else "❌"

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(
        text=f"{check(u['notify_orders'])} Уведомления о заказах",
        callback_data="toggle_notif:orders"
    ))
    builder.row(InlineKeyboardButton(
        text=f"{check(u['notify_promos'])} Акции и промокоды",
        callback_data="toggle_notif:promos"
    ))
    builder.row(InlineKeyboardButton(
        text=f"{check(u['notify_news'])} Новости магазина",
        callback_data="toggle_notif:news"
    ))
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="profile"))

    await cb.message.edit_text(
        "🔔 <b>Настройки уведомлений</b>\n\nВыберите, какие уведомления вы хотите получать:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("toggle_notif:"))
async def cb_toggle_notif(cb: CallbackQuery):
    notif_type = cb.data.split(":")[1]
    field_map  = {
        "orders": "notify_orders",
        "promos": "notify_promos",
        "news":   "notify_news"
    }
    field = field_map.get(notif_type)
    if not field:
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute(f"UPDATE users SET {field} = CASE WHEN {field}=1 THEN 0 ELSE 1 END WHERE id=?",
              (cb.from_user.id,))
    conn.commit()
    conn.close()

    await cb.answer("✅ Настройки сохранены")
    await cb_notif_settings(cb)


@dp.callback_query(F.data.startswith("my_notifications:"))
async def cb_my_notifications(cb: CallbackQuery):
    page    = int(cb.data.split(":")[1])
    user_id = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT * FROM notifications WHERE user_id=?
        ORDER BY created_at DESC
    """, (user_id,))
    all_notifs = c.fetchall()

    c.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()

    if not all_notifs:
        await cb.message.edit_text(
            "🔔 <b>Уведомлений нет</b>",
            parse_mode="HTML",
            reply_markup=kb_back("profile")
        )
        return

    notifs, cur_page, total_pages = paginate(all_notifs, page, 5)

    text_parts = [f"🔔 <b>МОИ УВЕДОМЛЕНИЯ</b> (стр. {cur_page}/{total_pages})\n"]
    for n in notifs:
        read_icon = "📖" if n["is_read"] else "🔵"
        text_parts.append(
            f"{read_icon} <b>{n['title']}</b>\n"
            f"   {n['text']}\n"
            f"   <i>{format_date(n['created_at'])}</i>\n"
        )

    builder = InlineKeyboardBuilder()
    nav = []
    if cur_page > 1:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"my_notifications:{cur_page-1}"))
    nav.append(InlineKeyboardButton(text=f"{cur_page}/{total_pages}", callback_data="noop"))
    if cur_page < total_pages:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"my_notifications:{cur_page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="profile"))

    await cb.message.edit_text(
        "\n".join(text_parts),
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                            ПОДДЕРЖКА (ТИКЕТЫ)                               ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

@dp.callback_query(F.data == "support_menu")
async def cb_support_menu(cb: CallbackQuery):
    support_time = get_setting("support_answer_time", "До 24 часов")
    await cb.message.edit_text(
        f"<b>Поддержка</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"🕐  Время ответа: <b>{support_time}</b>\n\n"
        "Возник вопрос? Создайте обращение — "
        "мы ответим как можно скорее.",
        parse_mode="HTML",
        reply_markup=kb_support_menu(cb.from_user.id)
    )


@dp.callback_query(F.data == "create_ticket")
async def cb_create_ticket(cb: CallbackQuery, state: FSMContext):
    await state.set_state(UserStates.support_subject)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="support_menu"))
    await cb.message.edit_text(
        "✉️ <b>Новое обращение</b>\n\nВведите тему обращения:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(UserStates.support_subject)
async def msg_support_subject(message: types.Message, state: FSMContext):
    await state.update_data(ticket_subject=message.text.strip())
    await state.set_state(UserStates.support_message)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="support_menu"))
    await message.answer(
        "📝 <b>Опишите вашу проблему подробно:</b>",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(UserStates.support_message)
async def msg_support_message(message: types.Message, state: FSMContext):
    data    = await state.get_data()
    subject = data.get("ticket_subject", "Обращение")
    await state.clear()

    user_id = message.from_user.id
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("""
        INSERT INTO support_tickets (user_id, subject, status, created_at, updated_at)
        VALUES (?,?,'open',?,?)
    """, (user_id, subject, now_iso(), now_iso()))
    ticket_id = c.lastrowid

    c.execute("""
        INSERT INTO ticket_messages (ticket_id, user_id, text, is_admin, created_at)
        VALUES (?,?,?,0,?)
    """, (ticket_id, user_id, message.text, now_iso()))
    conn.commit()
    conn.close()

    await message.answer(
        f"✅ <b>Обращение #{ticket_id} создано!</b>\n\n"
        f"📋 Тема: {subject}\n\n"
        "⏳ Ожидайте ответа администратора.",
        parse_mode="HTML",
        reply_markup=kb_back_to_menu()
    )

    if NOTIFY_NEW_SUPPORT:
        await notify_admins(
            f"📞 <b>Новое обращение #{ticket_id}</b>\n\n"
            f"👤 От: {message.from_user.full_name} (@{message.from_user.username or '—'})\n"
            f"🆔 ID: {user_id}\n"
            f"📋 Тема: {subject}\n\n"
            f"📝 {message.text[:500]}"
        )

    log_action(user_id, "create_ticket", f"ticket_id={ticket_id}")


@dp.callback_query(F.data.startswith("my_tickets:"))
async def cb_my_tickets(cb: CallbackQuery):
    page    = int(cb.data.split(":")[1])
    user_id = cb.from_user.id
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("""
        SELECT * FROM support_tickets WHERE user_id=? ORDER BY id DESC
    """, (user_id,))
    all_tickets = c.fetchall()
    conn.close()

    if not all_tickets:
        await cb.message.edit_text(
            "📋 <b>У вас нет обращений</b>",
            parse_mode="HTML",
            reply_markup=kb_support_menu(user_id)
        )
        return

    tickets, cur_page, total_pages = paginate(all_tickets, page, 5)

    builder = InlineKeyboardBuilder()
    status_icons = {"open": "🟢", "closed": "🔴", "answered": "🔵"}
    for t in tickets:
        icon = status_icons.get(t["status"], "⚪")
        builder.row(InlineKeyboardButton(
            text=f"{icon} #{t['id']} | {truncate(t['subject'], 25)}",
            callback_data=f"ticket:{t['id']}"
        ))

    nav = []
    if cur_page > 1:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"my_tickets:{cur_page-1}"))
    nav.append(InlineKeyboardButton(text=f"{cur_page}/{total_pages}", callback_data="noop"))
    if cur_page < total_pages:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"my_tickets:{cur_page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="support_menu"))

    await cb.message.edit_text(
        f"📋 <b>МОИ ОБРАЩЕНИЯ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("ticket:"))
async def cb_ticket_view(cb: CallbackQuery):
    ticket_id = int(cb.data.split(":")[1])
    user_id   = cb.from_user.id

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM support_tickets WHERE id=? AND user_id=?", (ticket_id, user_id))
    ticket = c.fetchone()

    if not ticket:
        await cb.answer("❌ Тикет не найден", show_alert=True)
        conn.close()
        return

    c.execute("SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY created_at", (ticket_id,))
    messages = c.fetchall()
    conn.close()

    status_labels = {"open": "🟢 Открыт", "closed": "🔴 Закрыт", "answered": "🔵 Отвечен"}
    text = (
        f"📋 <b>ОБРАЩЕНИЕ #{ticket_id}</b>\n"
        f"Тема: {ticket['subject']}\n"
        f"Статус: {status_labels.get(ticket['status'], ticket['status'])}\n"
        f"Дата: {format_date(ticket['created_at'])}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
    )

    for msg in messages[-10:]:
        if msg["is_admin"]:
            text += f"💬 <b>Поддержка:</b> {msg['text']}\n<i>{format_date(msg['created_at'])}</i>\n\n"
        else:
            text += f"👤 <b>Вы:</b> {msg['text']}\n<i>{format_date(msg['created_at'])}</i>\n\n"

    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=kb_ticket(ticket_id, ticket["status"])
    )


@dp.callback_query(F.data.startswith("ticket_reply:"))
async def cb_ticket_reply(cb: CallbackQuery, state: FSMContext):
    ticket_id = int(cb.data.split(":")[1])
    await state.set_state(UserStates.support_reply)
    await state.update_data(reply_ticket_id=ticket_id)

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"ticket:{ticket_id}"))
    await cb.message.edit_text(
        "✉️ Введите ваше сообщение:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(UserStates.support_reply)
async def msg_ticket_reply(message: types.Message, state: FSMContext):
    data      = await state.get_data()
    ticket_id = data.get("reply_ticket_id")
    await state.clear()

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM support_tickets WHERE id=? AND user_id=?",
              (ticket_id, message.from_user.id))
    ticket = c.fetchone()

    if not ticket or ticket["status"] == "closed":
        await message.answer("❌ Тикет закрыт или не найден", reply_markup=kb_back_to_menu())
        conn.close()
        return

    c.execute("""
        INSERT INTO ticket_messages (ticket_id, user_id, text, is_admin, created_at)
        VALUES (?,?,?,0,?)
    """, (ticket_id, message.from_user.id, message.text, now_iso()))
    c.execute("UPDATE support_tickets SET status='open', updated_at=? WHERE id=?",
              (now_iso(), ticket_id))
    conn.commit()
    conn.close()

    await message.answer(
        "✅ Сообщение отправлено!",
        reply_markup=kb_back(f"ticket:{ticket_id}")
    )

    await notify_admins(
        f"📩 <b>Новое сообщение в тикете #{ticket_id}</b>\n\n"
        f"👤 От: {message.from_user.full_name} (ID: {message.from_user.id})\n\n"
        f"📝 {message.text[:500]}"
    )


@dp.callback_query(F.data.startswith("close_ticket:"))
async def cb_close_ticket(cb: CallbackQuery):
    ticket_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("UPDATE support_tickets SET status='closed', closed_at=?, updated_at=? WHERE id=? AND user_id=?",
              (now_iso(), now_iso(), ticket_id, cb.from_user.id))
    conn.commit()
    conn.close()

    await cb.answer("✅ Обращение закрыто")
    await cb.message.edit_text(
        f"✅ <b>Обращение #{ticket_id} закрыто</b>",
        parse_mode="HTML",
        reply_markup=kb_back("support_menu")
    )


# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║═══════════════════════ ADMIN ПАНЕЛЬ ═══════════════════════════════════════║
# ╚══════════════════════════════════════════════════════════════════════════════╝

def admin_required(func):
    @wraps(func)
    async def wrapper(event, *args, **kwargs):
        user_id = event.from_user.id if hasattr(event, 'from_user') else 0
        if not is_admin(user_id):
            if isinstance(event, CallbackQuery):
                await event.answer("❌ Нет доступа", show_alert=True)
            elif isinstance(event, Message):
                await event.answer("❌ Нет доступа")
            return
        return await func(event, *args, **kwargs)
    return wrapper


@dp.callback_query(F.data == "admin_panel")
async def cb_admin_panel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Нет доступа", show_alert=True)
        return

    await cb.message.edit_text(
        "<b>Панель администратора</b>\n"
        "<code>─────────────────────</code>\n\n"
        "Выберите раздел 👇",
        parse_mode="HTML",
        reply_markup=kb_admin_panel()
    )


# ─── НАЛИЧИЕ ТОВАРОВ ──────────────────────────────────────────────────────────

@dp.callback_query(F.data == "adm_stock")
async def cb_adm_stock(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("Нет доступа", show_alert=True)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.name, p.price, p.stock, p.is_active,
               cat.name as cat_name, cat.emoji as cat_emoji
        FROM products p
        JOIN categories cat ON p.category_id = cat.id
        ORDER BY cat.sort_order, cat.name, p.name
    """)
    products = c.fetchall()
    conn.close()

    if not products:
        await cb.message.edit_text(
            "<b>Наличие товаров</b>\n"
            "<code>─────────────────────</code>\n\n"
            "Товаров нет",
            parse_mode="HTML",
            reply_markup=kb_back("admin_panel")
        )
        return

    lines = [
        "<b>Наличие товаров</b>\n"
        "<code>─────────────────────</code>\n"
    ]

    current_cat = None
    for p in products:
        cat_label = f"{p['cat_emoji']}  {p['cat_name']}"
        if cat_label != current_cat:
            current_cat = cat_label
            lines.append(f"\n<b>{cat_label}</b>")

        dot    = "🟢" if p["stock"] > 0 else "🔴"
        hidden = "  <i>(скрыт)</i>" if not p["is_active"] else ""
        stock  = f"{p['stock']} шт." if p["stock"] > 0 else "нет"
        lines.append(
            f"  {dot}  {p['name']}{hidden}\n"
            f"       💵 {format_price(p['price'])}   ·   📦 {stock}"
        )

    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "\n\n<i>...список обрезан</i>"

    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=kb_back("admin_panel")
    )


@dp.message(Command("admin"))
async def cmd_admin(message: types.Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer(
        "<b>Панель администратора</b>\n"
        "<code>─────────────────────</code>\n\n"
        "Выберите раздел 👇",
        parse_mode="HTML",
        reply_markup=kb_admin_panel()
    )


# ─── СТАТИСТИКА ────────────────────────────────────────────────────────────────

@dp.callback_query(F.data == "adm_stats")
async def cb_adm_stats(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return

    conn = get_conn()
    c    = conn.cursor()

    c.execute("SELECT COUNT(*) as cnt FROM users")
    total_users = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM users WHERE DATE(registered_at) = DATE('now')")
    new_today = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM users WHERE DATE(registered_at) >= DATE('now', '-7 days')")
    new_week  = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM users WHERE is_banned=1")
    banned    = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt, COALESCE(SUM(total_price),0) as rev FROM orders WHERE status='paid'")
    orders_row = c.fetchone()
    total_orders, total_rev = orders_row["cnt"], orders_row["rev"]

    c.execute("""
        SELECT COUNT(*) as cnt, COALESCE(SUM(total_price),0) as rev
        FROM orders WHERE status='paid' AND DATE(paid_at) = DATE('now')
    """)
    today_row = c.fetchone()

    c.execute("""
        SELECT COUNT(*) as cnt, COALESCE(SUM(total_price),0) as rev
        FROM orders WHERE status='paid' AND DATE(paid_at) >= DATE('now', '-7 days')
    """)
    week_row = c.fetchone()

    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE status='pending'")
    pending_orders = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM products WHERE is_active=1")
    active_prods = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM products WHERE stock=0 AND is_active=1")
    out_of_stock = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM moneybacks WHERE status='pending'")
    pending_mb = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM support_tickets WHERE status='open'")
    open_tickets = c.fetchone()["cnt"]

    c.execute("SELECT COUNT(*) as cnt FROM reviews WHERE is_approved=0")
    pending_reviews = c.fetchone()["cnt"]

    conn.close()

    text = (
        f"<b>Статистика магазина</b>\n"
        f"<code>─────────────────────</code>\n\n"

        f"<b>👥 Пользователи</b>\n"
        f"  Всего: <b>{total_users}</b>\n"
        f"  Сегодня: <b>{new_today}</b>   За неделю: <b>{new_week}</b>\n"
        f"  Заблокировано: <b>{banned}</b>\n\n"

        f"<b>🛒 Заказы</b>\n"
        f"  Оплаченных: <b>{total_orders}</b>   Выручка: <b>{format_price(total_rev)}</b>\n"
        f"  Сегодня: <b>{today_row['cnt']}</b>  /  {format_price(today_row['rev'])}\n"
        f"  Неделя: <b>{week_row['cnt']}</b>  /  {format_price(week_row['rev'])}\n"
        f"  Ожидают оплаты: <b>{pending_orders}</b>\n\n"

        f"<b>📦 Товары</b>\n"
        f"  Активных: <b>{active_prods}</b>   Нет в наличии: <b>{out_of_stock}</b>\n\n"

        f"<b>⚠️ Требуют внимания</b>\n"
        f"  Манибэк-запросы: <b>{pending_mb}</b>\n"
        f"  Открытых тикетов: <b>{open_tickets}</b>\n"
        f"  Отзывов на модерации: <b>{pending_reviews}</b>\n"
    )

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📈  Расширенная аналитика", callback_data="adm_analytics"))
    builder.row(InlineKeyboardButton(text="🔴  Назад",                  callback_data="admin_panel"))
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())


# ─── АНАЛИТИКА ────────────────────────────────────────────────────────────────

@dp.callback_query(F.data == "adm_analytics")
async def cb_adm_analytics(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return

    conn = get_conn()
    c    = conn.cursor()

    c.execute("""
        SELECT p.name, SUM(oi.quantity) as sold, SUM(oi.price * oi.quantity) as revenue
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        WHERE o.status='paid'
        GROUP BY oi.product_id
        ORDER BY sold DESC LIMIT 5
    """)
    top_products = c.fetchall()

    c.execute("""
        SELECT cat.name, SUM(oi.quantity) as sold
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        JOIN categories cat ON p.category_id = cat.id
        WHERE o.status='paid'
        GROUP BY cat.id ORDER BY sold DESC LIMIT 3
    """)
    top_cats = c.fetchall()

    c.execute("""
        SELECT u.full_name, u.username, u.total_spent, u.total_orders
        FROM users u WHERE u.total_spent > 0
        ORDER BY u.total_spent DESC LIMIT 5
    """)
    top_users = c.fetchall()

    c.execute("SELECT AVG(total_price) as avg FROM orders WHERE status='paid'")
    avg_check = c.fetchone()["avg"] or 0

    c.execute("SELECT COUNT(*) as cnt FROM orders")
    total_created = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE status='paid'")
    total_paid    = c.fetchone()["cnt"]
    conversion    = round(total_paid / total_created * 100, 1) if total_created else 0

    conn.close()

    text = (
        f"<b>Аналитика</b>\n"
        f"<code>─────────────────────</code>\n\n"
        f"💵  Средний чек: <b>{format_price(avg_check)}</b>\n"
        f"📊  Конверсия: <b>{conversion}%</b>  ({total_paid}/{total_created})\n\n"
        f"<b>🔥 Топ товаров:</b>\n"
    )
    for i, p in enumerate(top_products, 1):
        text += f"  {i}. {truncate(p['name'], 20)} — {p['sold']} шт. ({format_price(p['revenue'])})\n"

    text += f"\n<b>📂 Топ категорий:</b>\n"
    for i, c_row in enumerate(top_cats, 1):
        text += f"  {i}. {c_row['name']} — {c_row['sold']} шт.\n"

    text += f"\n<b>👑 Топ покупателей:</b>\n"
    for i, u in enumerate(top_users, 1):
        name = u["full_name"] or u["username"] or "Аноним"
        text += f"  {i}. {truncate(name, 15)} — {format_price(u['total_spent'])} ({u['total_orders']} зак.)\n"

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🔴  Назад", callback_data="adm_stats"))
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())


# ─── УПРАВЛЕНИЕ КАТЕГОРИЯМИ ────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_cats:"))
async def cb_adm_cats(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM categories ORDER BY sort_order, name")
    all_cats = c.fetchall()
    conn.close()

    if not all_cats:
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ Добавить", callback_data="adm_add_cat"))
        builder.row(InlineKeyboardButton(text="◀️ Назад",   callback_data="admin_panel"))
        await cb.message.edit_text(
            "📂 <b>Категорий нет</b>",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )
        return

    cats, cur_page, total_pages = paginate(all_cats, page, 8)
    await cb.message.edit_text(
        f"📂 <b>КАТЕГОРИИ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=kb_admin_categories(cats, cur_page, total_pages)
    )


@dp.callback_query(F.data == "adm_add_cat")
async def cb_adm_add_cat(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.add_cat_name)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_cats:1"))
    await cb.message.edit_text(
        "📂 <b>Новая категория</b>\n\nВведите название:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(AdminStates.add_cat_name)
async def msg_adm_add_cat_name(message: types.Message, state: FSMContext):
    await state.update_data(cat_name=message.text.strip())
    await state.set_state(AdminStates.add_cat_emoji)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📦 По умолчанию", callback_data="adm_cat_emoji_default"))
    await message.answer(
        "😀 Введите эмодзи для категории (или нажмите кнопку):",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data == "adm_cat_emoji_default")
async def cb_adm_cat_emoji_default(cb: CallbackQuery, state: FSMContext):
    # ИСПРАВЛЕНО: проверяем что мы в правильном состоянии
    current_state = await state.get_state()
    if current_state != AdminStates.add_cat_emoji:
        await cb.answer("❌ Неверное состояние", show_alert=True)
        return
    await _save_new_category(cb.from_user.id, "📦", cb, state)


@dp.message(AdminStates.add_cat_emoji)
async def msg_adm_add_cat_emoji(message: types.Message, state: FSMContext):
    emoji = message.text.strip()[:4]
    await _save_new_category(message.from_user.id, emoji, message, state)


async def _save_new_category(user_id: int, emoji: str, event, state: FSMContext):
    data = await state.get_data()
    name = data.get("cat_name", "")
    await state.clear()

    if not name:
        text   = "❌ Название категории не указано. Попробуйте снова."
        markup = kb_back("adm_cats:1")
        if isinstance(event, Message):
            await event.answer(text, reply_markup=markup)
        else:
            await event.message.edit_text(text, reply_markup=markup)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("INSERT INTO categories (name, emoji, created_at) VALUES (?,?,?)",
              (name, emoji, now_iso()))
    conn.commit()
    conn.close()

    text   = f"✅ Категория <b>{emoji} {name}</b> добавлена!"
    markup = kb_back("adm_cats:1")
    if isinstance(event, Message):
        await event.answer(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)

    log_action(user_id, "add_category", name)


@dp.callback_query(F.data.startswith("adm_cat_edit:"))
async def cb_adm_cat_edit(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    cat_id = int(cb.data.split(":")[1])
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("SELECT * FROM categories WHERE id=?", (cat_id,))
    cat = c.fetchone()
    c.execute("SELECT COUNT(*) as cnt FROM products WHERE category_id=? AND is_active=1", (cat_id,))
    prod_cnt = c.fetchone()["cnt"]
    conn.close()

    if not cat:
        await cb.answer("Категория не найдена", show_alert=True)
        return

    text = (
        f"📂 <b>Категория: {cat['emoji']} {cat['name']}</b>\n\n"
        f"Товаров активных: <b>{prod_cnt}</b>\n"
        f"Статус: {'✅ Активна' if cat['is_active'] else '❌ Скрыта'}\n"
        f"Дата создания: {format_date(cat['created_at'])}"
    )
    await cb.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=kb_admin_edit_category(cat_id, cat["is_active"])
    )


@dp.callback_query(F.data.startswith("adm_cat_toggle:"))
async def cb_adm_cat_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    cat_id = int(cb.data.split(":")[1])
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("UPDATE categories SET is_active = CASE WHEN is_active=1 THEN 0 ELSE 1 END WHERE id=?",
              (cat_id,))
    conn.commit()
    conn.close()
    await cb.answer("✅ Статус изменён")
    # ИСПРАВЛЕНО: передаём правильный cat_id напрямую, не переопределяем cb.data
    await _show_cat_edit(cb, cat_id)


async def _show_cat_edit(cb: CallbackQuery, cat_id: int):
    """Вспомогательная функция показа редактирования категории."""
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("SELECT * FROM categories WHERE id=?", (cat_id,))
    cat = c.fetchone()
    c.execute("SELECT COUNT(*) as cnt FROM products WHERE category_id=? AND is_active=1", (cat_id,))
    prod_cnt = c.fetchone()["cnt"]
    conn.close()

    if not cat:
        await cb.answer("Категория не найдена", show_alert=True)
        return

    text = (
        f"📂 <b>Категория: {cat['emoji']} {cat['name']}</b>\n\n"
        f"Товаров активных: <b>{prod_cnt}</b>\n"
        f"Статус: {'✅ Активна' if cat['is_active'] else '❌ Скрыта'}\n"
        f"Дата создания: {format_date(cat['created_at'])}"
    )
    await cb.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=kb_admin_edit_category(cat_id, cat["is_active"])
    )


@dp.callback_query(F.data.startswith("adm_cat_del:"))
async def cb_adm_cat_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    cat_id = int(cb.data.split(":")[1])
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("SELECT COUNT(*) as cnt FROM products WHERE category_id=?", (cat_id,))
    if c.fetchone()["cnt"] > 0:
        await cb.answer("❌ Нельзя удалить — в категории есть товары", show_alert=True)
        conn.close()
        return
    c.execute("DELETE FROM categories WHERE id=?", (cat_id,))
    conn.commit()
    conn.close()
    await cb.answer("✅ Категория удалена")
    await cb.message.edit_text(
        "✅ Категория удалена",
        reply_markup=kb_back("adm_cats:1")
    )


@dp.callback_query(F.data.startswith("adm_cat_name:"))
async def cb_adm_cat_name(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    cat_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_cat_name)
    await state.update_data(edit_cat_id=cat_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_cat_edit:{cat_id}"))
    await cb.message.edit_text("✏️ Введите новое название категории:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_cat_name)
async def msg_adm_edit_cat_name(message: types.Message, state: FSMContext):
    data   = await state.get_data()
    cat_id = data.get("edit_cat_id")
    await state.clear()
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("UPDATE categories SET name=? WHERE id=?", (message.text.strip(), cat_id))
    conn.commit()
    conn.close()
    await message.answer("✅ Название обновлено", reply_markup=kb_back(f"adm_cat_edit:{cat_id}"))


@dp.callback_query(F.data.startswith("adm_cat_emoji:"))
async def cb_adm_cat_emoji(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    cat_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_cat_emoji)
    await state.update_data(edit_cat_id=cat_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_cat_edit:{cat_id}"))
    await cb.message.edit_text("😀 Введите новый эмодзи:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_cat_emoji)
async def msg_adm_edit_cat_emoji(message: types.Message, state: FSMContext):
    data   = await state.get_data()
    cat_id = data.get("edit_cat_id")
    await state.clear()
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("UPDATE categories SET emoji=? WHERE id=?", (message.text.strip()[:4], cat_id))
    conn.commit()
    conn.close()
    await message.answer("✅ Эмодзи обновлён", reply_markup=kb_back(f"adm_cat_edit:{cat_id}"))


# ─── УПРАВЛЕНИЕ ТОВАРАМИ ──────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_prods:"))
async def cb_adm_prods(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.*, cat.name as cat_name
        FROM products p JOIN categories cat ON p.category_id=cat.id
        ORDER BY p.is_active DESC, p.category_id, p.name
    """)
    all_prods = c.fetchall()
    conn.close()

    if not all_prods:
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ Добавить товар", callback_data="adm_add_prod_start"))
        builder.row(InlineKeyboardButton(text="◀️ Назад",          callback_data="admin_panel"))
        await cb.message.edit_text("📦 <b>Товаров нет</b>", parse_mode="HTML", reply_markup=builder.as_markup())
        return

    prods, cur_page, total_pages = paginate(all_prods, page, 8)
    await cb.message.edit_text(
        f"📦 <b>ТОВАРЫ</b> (стр. {cur_page}/{total_pages}, всего: {len(all_prods)})",
        parse_mode="HTML",
        reply_markup=kb_admin_products(prods, cur_page, total_pages)
    )


@dp.callback_query(F.data == "adm_add_prod_start")
async def cb_adm_add_prod_start(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT id, name, emoji FROM categories WHERE is_active=1 ORDER BY name")
    cats = c.fetchall()
    conn.close()

    if not cats:
        await cb.answer("❌ Нет активных категорий. Сначала создайте категорию.", show_alert=True)
        return

    await state.set_state(AdminStates.add_prod_category)
    builder = InlineKeyboardBuilder()
    for cat in cats:
        builder.row(InlineKeyboardButton(
            text=f"{cat['emoji']} {cat['name']}",
            callback_data=f"adm_select_cat_for_prod:{cat['id']}"
        ))
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_prods:1"))
    await cb.message.edit_text(
        "📦 <b>Новый товар</b>\n\nВыберите категорию:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("adm_select_cat_for_prod:"))
async def cb_adm_select_cat_for_prod(cb: CallbackQuery, state: FSMContext):
    cat_id = int(cb.data.split(":")[1])
    await state.update_data(new_prod_cat_id=cat_id)
    await state.set_state(AdminStates.add_prod_name)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_prods:1"))
    await cb.message.edit_text("✏️ Введите название товара:", reply_markup=builder.as_markup())


@dp.message(AdminStates.add_prod_name)
async def msg_adm_add_prod_name(message: types.Message, state: FSMContext):
    await state.update_data(new_prod_name=message.text.strip())
    await state.set_state(AdminStates.add_prod_desc)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Пропустить", callback_data="adm_skip_prod_desc"))
    await message.answer("📝 Введите описание товара:", reply_markup=builder.as_markup())


@dp.callback_query(F.data == "adm_skip_prod_desc")
async def cb_adm_skip_prod_desc(cb: CallbackQuery, state: FSMContext):
    await state.update_data(new_prod_desc="")
    await state.set_state(AdminStates.add_prod_price)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_prods:1"))
    await cb.message.edit_text("💰 Введите цену (например: 9.99):", reply_markup=builder.as_markup())


@dp.message(AdminStates.add_prod_desc)
async def msg_adm_add_prod_desc(message: types.Message, state: FSMContext):
    await state.update_data(new_prod_desc=message.text.strip())
    await state.set_state(AdminStates.add_prod_price)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_prods:1"))
    await message.answer("💰 Введите цену (например: 9.99):", reply_markup=builder.as_markup())


@dp.message(AdminStates.add_prod_price)
async def msg_adm_add_prod_price(message: types.Message, state: FSMContext):
    try:
        price = float(message.text.strip().replace(",", "."))
        if price <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректная цена. Введите число больше 0:")
        return

    await state.update_data(new_prod_price=price)
    await state.set_state(AdminStates.add_prod_photo)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Без фото", callback_data="adm_skip_prod_photo"))
    await message.answer("🖼 Отправьте фото товара:", reply_markup=builder.as_markup())


@dp.message(AdminStates.add_prod_stock)
async def msg_adm_add_prod_stock(message: types.Message, state: FSMContext):
    # Этот обработчик оставлен для совместимости, но не должен вызываться
    pass


@dp.callback_query(F.data == "adm_skip_prod_photo")
async def cb_adm_skip_prod_photo(cb: CallbackQuery, state: FSMContext):
    await _save_new_product(cb.from_user.id, "", cb, state)


@dp.message(AdminStates.add_prod_photo, F.photo)
async def msg_adm_add_prod_photo(message: types.Message, state: FSMContext):
    photo_id = message.photo[-1].file_id
    await _save_new_product(message.from_user.id, photo_id, message, state)


@dp.message(AdminStates.add_prod_photo)
async def msg_adm_add_prod_no_photo(message: types.Message, state: FSMContext):
    await message.answer("❌ Пожалуйста, отправьте фото (изображение), или нажмите «Без фото»")


async def _save_new_product(admin_id: int, photo_id: str, event, state: FSMContext):
    data = await state.get_data()
    await state.clear()

    cat_id = data.get("new_prod_cat_id")
    name   = data.get("new_prod_name", "")
    desc   = data.get("new_prod_desc", "")
    price  = data.get("new_prod_price", 0)

    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        INSERT INTO products (category_id, name, description, price, stock, photo_id, created_at, updated_at)
        VALUES (?,?,?,?,0,?,?,?)
    """, (cat_id, name, desc, price, photo_id, now_iso(), now_iso()))
    prod_id = c.lastrowid
    conn.commit()
    conn.close()

    text   = f"✅ <b>Товар добавлен!</b>\n\n🆔 #{prod_id}: {name}\n💰 {format_price(price)}\n\nТеперь добавьте цифровые ключи через кнопку 🔑 Ключи"
    markup = kb_back("adm_prods:1")

    if isinstance(event, Message):
        await event.answer(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)

    log_action(admin_id, "add_product", f"id={prod_id}, name={name}")


@dp.callback_query(F.data.startswith("adm_prod_edit:"))
async def cb_adm_prod_edit(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("""
        SELECT p.*, cat.name as cat_name
        FROM products p JOIN categories cat ON p.category_id=cat.id
        WHERE p.id=?
    """, (prod_id,))
    p = c.fetchone()
    conn.close()

    if not p:
        await cb.answer("Товар не найден", show_alert=True)
        return

    feat_icon = "🔥" if p["is_featured"] else "  "
    text = (
        f"📦 <b>{p['name']}</b>\n\n"
        f"📂 Категория: {p['cat_name']}\n"
        f"💰 Цена: {format_price(p['price'])}\n"
        f"📦 Остаток: {p['stock']}\n"
        f"👁 Просмотров: {p['views']}\n"
        f"⭐ Рейтинг: {p['rating']} ({p['reviews_count']} отзывов)\n"
        f"{feat_icon} Хит продаж: {'Да' if p['is_featured'] else 'Нет'}\n"
        f"Статус: {'✅ Активен' if p['is_active'] else '❌ Скрыт'}\n"
        f"Обновлён: {format_date(p['updated_at'])}"
    )
    await cb.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=kb_admin_edit_product(prod_id, p["is_active"])
    )


async def _show_prod_edit(cb: CallbackQuery, prod_id: int):
    """Вспомогательная функция показа редактирования товара."""
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT p.*, cat.name as cat_name
        FROM products p JOIN categories cat ON p.category_id=cat.id
        WHERE p.id=?
    """, (prod_id,))
    p = c.fetchone()
    conn.close()

    if not p:
        await cb.answer("Товар не найден", show_alert=True)
        return

    feat_icon = "🔥" if p["is_featured"] else "  "
    text = (
        f"📦 <b>{p['name']}</b>\n\n"
        f"📂 Категория: {p['cat_name']}\n"
        f"💰 Цена: {format_price(p['price'])}\n"
        f"📦 Остаток: {p['stock']}\n"
        f"👁 Просмотров: {p['views']}\n"
        f"⭐ Рейтинг: {p['rating']} ({p['reviews_count']} отзывов)\n"
        f"{feat_icon} Хит продаж: {'Да' if p['is_featured'] else 'Нет'}\n"
        f"Статус: {'✅ Активен' if p['is_active'] else '❌ Скрыт'}\n"
        f"Обновлён: {format_date(p['updated_at'])}"
    )
    await cb.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=kb_admin_edit_product(prod_id, p["is_active"])
    )


@dp.callback_query(F.data.startswith("adm_prod_toggle:"))
async def cb_adm_prod_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET is_active = CASE WHEN is_active=1 THEN 0 ELSE 1 END, updated_at=? WHERE id=?",
              (now_iso(), prod_id))
    conn.commit()
    conn.close()
    await cb.answer("✅ Статус изменён")
    # ИСПРАВЛЕНО: используем вспомогательную функцию вместо переопределения cb.data
    await _show_prod_edit(cb, prod_id)


@dp.callback_query(F.data.startswith("adm_prod_featured:"))
async def cb_adm_prod_featured(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET is_featured = CASE WHEN is_featured=1 THEN 0 ELSE 1 END WHERE id=?", (prod_id,))
    conn.commit()
    conn.close()
    await cb.answer("✅ Статус хита обновлён")
    # ИСПРАВЛЕНО: используем вспомогательную функцию
    await _show_prod_edit(cb, prod_id)


@dp.callback_query(F.data.startswith("adm_prod_del:"))
async def cb_adm_prod_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET is_active=0, stock=0, updated_at=? WHERE id=?", (now_iso(), prod_id))
    conn.commit()
    conn.close()
    await cb.answer("✅ Товар удалён из продажи")
    await cb.message.edit_text("✅ Товар удалён", reply_markup=kb_back("adm_prods:1"))


# ─── УПРАВЛЕНИЕ ЦИФРОВЫМИ КЛЮЧАМИ ТОВАРА ─────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_prod_keys:"))
async def cb_adm_prod_keys(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("SELECT name FROM products WHERE id=?", (prod_id,))
    prod = c.fetchone()
    c.execute("SELECT id, key_value, is_used FROM product_keys WHERE product_id=? ORDER BY id DESC", (prod_id,))
    keys = c.fetchall()
    conn.close()

    if not prod:
        await cb.answer("Товар не найден", show_alert=True)
        return

    total   = len(keys)
    free    = sum(1 for k in keys if not k["is_used"])
    used    = total - free

    lines = [f"🔑 <b>Ключи товара: {prod['name']}</b>\n",
             f"Всего: <b>{total}</b>  ·  Свободных: <b>{free}</b>  ·  Использовано: <b>{used}</b>\n"]
    for k in keys[:20]:
        status = "✅" if k["is_used"] else "🟢"
        lines.append(f"{status} <code>{k['key_value']}</code>")
    if total > 20:
        lines.append(f"\n<i>...ещё {total - 20} ключей</i>")

    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="➕  Добавить ключи", callback_data=f"adm_add_keys:{prod_id}"))
    builder.row(InlineKeyboardButton(text="🗑  Удалить свободные", callback_data=f"adm_del_free_keys:{prod_id}"))
    builder.row(InlineKeyboardButton(text="🔴  Назад", callback_data=f"adm_prod_edit:{prod_id}"))

    await cb.message.edit_text(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("adm_add_keys:"))
async def cb_adm_add_keys(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.add_prod_keys)
    await state.update_data(keys_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_prod_keys:{prod_id}"))
    await cb.message.edit_text(
        "🔑 <b>Добавление ключей</b>\n\n"
        "Введите ключи — <b>каждый с новой строки</b>:\n\n"
        "<i>Пример:\nKEY-1234-ABCD\nKEY-5678-EFGH</i>",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(AdminStates.add_prod_keys)
async def msg_adm_add_prod_keys(message: types.Message, state: FSMContext):
    data    = await state.get_data()
    prod_id = data.get("keys_prod_id")
    await state.clear()

    raw_keys = [k.strip() for k in message.text.strip().splitlines() if k.strip()]
    if not raw_keys:
        await message.answer("❌ Не найдено ни одного ключа", reply_markup=kb_back(f"adm_prod_keys:{prod_id}"))
        return

    conn = get_conn()
    c    = conn.cursor()
    added = 0
    for key_val in raw_keys:
        try:
            c.execute("INSERT INTO product_keys (product_id, key_value, created_at) VALUES (?,?,?)",
                      (prod_id, key_val, now_iso()))
            added += 1
        except Exception:
            pass

    # Обновляем stock в products по кол-ву свободных ключей
    c.execute("SELECT COUNT(*) as cnt FROM product_keys WHERE product_id=? AND is_used=0", (prod_id,))
    free_cnt = c.fetchone()["cnt"]
    c.execute("UPDATE products SET stock=?, updated_at=? WHERE id=?", (free_cnt, now_iso(), prod_id))
    conn.commit()
    conn.close()

    await message.answer(
        f"✅ Добавлено <b>{added}</b> ключей\nСвободных: <b>{free_cnt}</b>",
        parse_mode="HTML",
        reply_markup=kb_back(f"adm_prod_keys:{prod_id}")
    )
    log_action(message.from_user.id, "add_keys", f"prod={prod_id}, added={added}")


@dp.callback_query(F.data.startswith("adm_del_free_keys:"))
async def cb_adm_del_free_keys(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("DELETE FROM product_keys WHERE product_id=? AND is_used=0", (prod_id,))
    deleted = c.rowcount
    c.execute("UPDATE products SET stock=0, updated_at=? WHERE id=?", (now_iso(), prod_id))
    conn.commit()
    conn.close()
    await cb.answer(f"✅ Удалено {deleted} свободных ключей")
    # refresh view
    cb.data = f"adm_prod_keys:{prod_id}"
    await cb_adm_prod_keys(cb)



async def cb_adm_pedit_name(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_prod_name)
    await state.update_data(edit_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_prod_edit:{prod_id}"))
    await cb.message.edit_text("✏️ Введите новое название:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_prod_name)
async def msg_adm_edit_prod_name(message: types.Message, state: FSMContext):
    data    = await state.get_data()
    prod_id = data.get("edit_prod_id")
    await state.clear()
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET name=?, updated_at=? WHERE id=?",
              (message.text.strip(), now_iso(), prod_id))
    conn.commit()
    conn.close()
    await message.answer("✅ Название обновлено", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


@dp.callback_query(F.data.startswith("adm_pedit_desc:"))
async def cb_adm_pedit_desc(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_prod_desc)
    await state.update_data(edit_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_prod_edit:{prod_id}"))
    await cb.message.edit_text("📝 Введите новое описание:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_prod_desc)
async def msg_adm_edit_prod_desc(message: types.Message, state: FSMContext):
    data    = await state.get_data()
    prod_id = data.get("edit_prod_id")
    await state.clear()
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET description=?, updated_at=? WHERE id=?",
              (message.text.strip(), now_iso(), prod_id))
    conn.commit()
    conn.close()
    await message.answer("✅ Описание обновлено", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


@dp.callback_query(F.data.startswith("adm_pedit_price:"))
async def cb_adm_pedit_price(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_prod_price)
    await state.update_data(edit_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_prod_edit:{prod_id}"))
    await cb.message.edit_text("💰 Введите новую цену:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_prod_price)
async def msg_adm_edit_prod_price(message: types.Message, state: FSMContext):
    try:
        price = float(message.text.strip().replace(",", "."))
        if price <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректная цена:")
        return

    data    = await state.get_data()
    prod_id = data.get("edit_prod_id")
    await state.clear()
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET price=?, updated_at=? WHERE id=?", (price, now_iso(), prod_id))
    conn.commit()
    conn.close()
    await message.answer(f"✅ Цена обновлена: {format_price(price)}", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


@dp.callback_query(F.data.startswith("adm_pedit_stock:"))
async def cb_adm_pedit_stock(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_prod_stock)
    await state.update_data(edit_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_prod_edit:{prod_id}"))
    await cb.message.edit_text("📦 Введите новое количество:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_prod_stock)
async def msg_adm_edit_prod_stock(message: types.Message, state: FSMContext):
    try:
        stock = int(message.text.strip())
        if stock < 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректное количество:")
        return

    data    = await state.get_data()
    prod_id = data.get("edit_prod_id")
    await state.clear()
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET stock=?, updated_at=? WHERE id=?", (stock, now_iso(), prod_id))
    conn.commit()
    conn.close()
    await message.answer(f"✅ Остаток обновлён: {stock} шт.", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


@dp.callback_query(F.data.startswith("adm_pedit_photo:"))
async def cb_adm_pedit_photo(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.edit_prod_photo)
    await state.update_data(edit_prod_id=prod_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="🗑 Удалить фото", callback_data=f"adm_del_photo:{prod_id}"))
    builder.row(InlineKeyboardButton(text="❌ Отмена",       callback_data=f"adm_prod_edit:{prod_id}"))
    await cb.message.edit_text("🖼 Отправьте новое фото товара:", reply_markup=builder.as_markup())


@dp.message(AdminStates.edit_prod_photo, F.photo)
async def msg_adm_edit_prod_photo(message: types.Message, state: FSMContext):
    data     = await state.get_data()
    prod_id  = data.get("edit_prod_id")
    photo_id = message.photo[-1].file_id
    await state.clear()
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("UPDATE products SET photo_id=?, updated_at=? WHERE id=?", (photo_id, now_iso(), prod_id))
    conn.commit()
    conn.close()
    await message.answer("✅ Фото обновлено", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


@dp.callback_query(F.data.startswith("adm_del_photo:"))
async def cb_adm_del_photo(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    prod_id = int(cb.data.split(":")[1])
    await state.clear()
    conn    = get_conn()
    c       = conn.cursor()
    c.execute("UPDATE products SET photo_id='', updated_at=? WHERE id=?", (now_iso(), prod_id))
    conn.commit()
    conn.close()
    await cb.answer("✅ Фото удалено")
    await cb.message.edit_text("✅ Фото товара удалено", reply_markup=kb_back(f"adm_prod_edit:{prod_id}"))


# ─── УПРАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯМИ ────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_users:"))
async def cb_adm_users(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM users ORDER BY registered_at DESC")
    all_users = c.fetchall()
    conn.close()

    if not all_users:
        await cb.message.edit_text("👥 Пользователей нет", reply_markup=kb_back("admin_panel"))
        return

    users, cur_page, total_pages = paginate(all_users, page, USERS_PER_PAGE)
    await cb.message.edit_text(
        f"👥 <b>ПОЛЬЗОВАТЕЛИ</b> (стр. {cur_page}/{total_pages}, всего: {len(all_users)})",
        parse_mode="HTML",
        reply_markup=kb_admin_users(users, cur_page, total_pages)
    )


@dp.callback_query(F.data.startswith("adm_user:"))
async def cb_adm_user(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])
    await _show_user_profile(cb, target_id)


async def _show_user_profile(cb: CallbackQuery, target_id: int):
    """Вспомогательная функция показа профиля пользователя в админке."""
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM users WHERE id=?", (target_id,))
    u = c.fetchone()
    c.execute("SELECT COUNT(*) as cnt FROM orders WHERE user_id=? AND status='paid'", (target_id,))
    paid_orders = c.fetchone()["cnt"]
    c.execute("SELECT COUNT(*) as cnt FROM support_tickets WHERE user_id=? AND status='open'", (target_id,))
    open_tickets = c.fetchone()["cnt"]
    conn.close()

    if not u:
        await cb.answer("Пользователь не найден", show_alert=True)
        return

    is_adm = u["is_admin"] or target_id in ADMIN_IDS
    text = (
        f"👤 <b>ПОЛЬЗОВАТЕЛЬ</b>\n\n"
        f"🆔 ID: <code>{u['id']}</code>\n"
        f"👤 Имя: {u['full_name'] or '—'}\n"
        f"🔗 @{u['username'] or '—'}\n"
        f"💰 Баланс: <b>{format_price(u['balance'])}</b>\n"
        f"💸 Потрачено: <b>{format_price(u['total_spent'])}</b>\n"
        f"📦 Оплаченных заказов: <b>{paid_orders}</b>\n"
        f"📞 Открытых тикетов: <b>{open_tickets}</b>\n"
        f"👥 Рефералов: <b>{u['referral_count']}</b>\n"
        f"🚫 Заблокирован: {'Да — ' + (u['ban_reason'] or '—') if u['is_banned'] else 'Нет'}\n"
        f"⚙️ Администратор: {'Да' if is_adm else 'Нет'}\n"
        f"📅 Регистрация: {format_date(u['registered_at'])}\n"
        f"🕐 Активность: {format_date(u['last_active'])}\n"
    )
    if u["notes"]:
        text += f"📝 Заметка: {u['notes']}\n"

    await cb.message.edit_text(
        text, parse_mode="HTML",
        reply_markup=kb_admin_user_actions(target_id, u["is_banned"], int(is_adm))
    )


@dp.callback_query(F.data == "adm_search_user")
async def cb_adm_search_user(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.search_user)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_users:1"))
    await cb.message.edit_text(
        "🔍 Введите имя, username или ID пользователя:",
        reply_markup=builder.as_markup()
    )


@dp.message(AdminStates.search_user)
async def msg_adm_search_user(message: types.Message, state: FSMContext):
    await state.clear()
    query = message.text.strip()
    conn  = get_conn()
    c     = conn.cursor()

    if query.isdigit():
        c.execute("SELECT * FROM users WHERE id=?", (int(query),))
        users = c.fetchall()
    else:
        q = f"%{query}%"
        c.execute("SELECT * FROM users WHERE username LIKE ? OR full_name LIKE ?", (q, q))
        users = c.fetchall()

    conn.close()

    if not users:
        await message.answer("❌ Пользователи не найдены", reply_markup=kb_back("adm_users:1"))
        return

    if len(users) == 1:
        target_id = users[0]["id"]
        builder   = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="👤 Открыть профиль", callback_data=f"adm_user:{target_id}"))
        await message.answer(
            f"✅ Найден: {users[0]['full_name'] or users[0]['username']} (ID: {target_id})",
            reply_markup=builder.as_markup()
        )
    else:
        builder = InlineKeyboardBuilder()
        for u in users[:10]:
            name = u["full_name"] or u["username"] or str(u["id"])
            builder.row(InlineKeyboardButton(
                text=f"{name} | {format_price(u['total_spent'])}",
                callback_data=f"adm_user:{u['id']}"
            ))
        builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="adm_users:1"))
        await message.answer(
            f"🔍 Найдено: {len(users)} пользователей",
            reply_markup=builder.as_markup()
        )


@dp.callback_query(F.data.startswith("adm_add_bal:"))
async def cb_adm_add_bal(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.add_balance_amount)
    await state.update_data(balance_target_id=target_id, balance_action="add")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_user:{target_id}"))
    await cb.message.edit_text(
        f"➕ <b>Начисление баланса</b>\n\nПользователь ID: {target_id}\nВведите сумму:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("adm_sub_bal:"))
async def cb_adm_sub_bal(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.sub_balance_amount)
    await state.update_data(balance_target_id=target_id, balance_action="sub")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_user:{target_id}"))
    await cb.message.edit_text(
        f"➖ <b>Списание баланса</b>\n\nПользователь ID: {target_id}\nВведите сумму:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )


@dp.message(AdminStates.add_balance_amount)
async def msg_adm_add_balance(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.strip().replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректная сумма. Введите число больше 0:")
        return

    data      = await state.get_data()
    target_id = data.get("balance_target_id")
    await state.clear()

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE users SET balance=balance+? WHERE id=?", (amount, target_id))
    c.execute("SELECT balance FROM users WHERE id=?", (target_id,))
    new_balance = c.fetchone()["balance"]

    c.execute("""
        INSERT INTO notifications (user_id, type, title, text, created_at)
        VALUES (?,?,?,?,?)
    """, (
        target_id, "balance",
        "💰 Пополнение баланса",
        f"Администратор начислил вам {format_price(amount)}. Новый баланс: {format_price(new_balance)}",
        now_iso()
    ))
    conn.commit()
    conn.close()

    await message.answer(
        f"✅ Начислено <b>{format_price(amount)}</b>\n"
        f"Новый баланс: <b>{format_price(new_balance)}</b>",
        parse_mode="HTML",
        reply_markup=kb_back(f"adm_user:{target_id}")
    )
    await safe_send(target_id,
        f"💰 <b>Пополнение баланса!</b>\n\nАдминистратор начислил: <b>{format_price(amount)}</b>\nВаш баланс: <b>{format_price(new_balance)}</b>",
        parse_mode="HTML"
    )
    log_action(message.from_user.id, "add_balance", f"target={target_id}, amount={amount}")


@dp.message(AdminStates.sub_balance_amount)
async def msg_adm_sub_balance(message: types.Message, state: FSMContext):
    try:
        amount = float(message.text.strip().replace(",", "."))
        if amount <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректная сумма:")
        return

    data      = await state.get_data()
    target_id = data.get("balance_target_id")
    await state.clear()

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE users SET balance=MAX(0, balance-?) WHERE id=?", (amount, target_id))
    c.execute("SELECT balance FROM users WHERE id=?", (target_id,))
    new_balance = c.fetchone()["balance"]
    conn.commit()
    conn.close()

    await message.answer(
        f"✅ Списано <b>{format_price(amount)}</b>\n"
        f"Новый баланс: <b>{format_price(new_balance)}</b>",
        parse_mode="HTML",
        reply_markup=kb_back(f"adm_user:{target_id}")
    )
    log_action(message.from_user.id, "sub_balance", f"target={target_id}, amount={amount}")


# ─── БАН / РАЗБАН ─────────────────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_toggle_ban:"))
async def cb_adm_toggle_ban(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])

    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT is_banned FROM users WHERE id=?", (target_id,))
    u = c.fetchone()
    conn.close()

    if not u:
        await cb.answer("Пользователь не найден", show_alert=True)
        return

    if u["is_banned"]:
        conn = get_conn()
        c    = conn.cursor()
        c.execute("UPDATE users SET is_banned=0, ban_reason='' WHERE id=?", (target_id,))
        conn.commit()
        conn.close()
        await cb.answer("✅ Пользователь разбанен")
        log_action(cb.from_user.id, "unban_user", str(target_id))
        # ИСПРАВЛЕНО: используем вспомогательную функцию
        await _show_user_profile(cb, target_id)
    else:
        await state.set_state(AdminStates.ban_reason)
        await state.update_data(ban_target_id=target_id)
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_user:{target_id}"))
        await cb.message.edit_text(
            f"🚫 <b>Бан пользователя {target_id}</b>\n\nВведите причину бана:",
            parse_mode="HTML",
            reply_markup=builder.as_markup()
        )


@dp.message(AdminStates.ban_reason)
async def msg_adm_ban_reason(message: types.Message, state: FSMContext):
    data      = await state.get_data()
    target_id = data.get("ban_target_id")
    await state.clear()

    reason = message.text.strip()
    conn   = get_conn()
    c      = conn.cursor()
    c.execute("UPDATE users SET is_banned=1, ban_reason=? WHERE id=?", (reason, target_id))
    conn.commit()
    conn.close()

    await message.answer(
        f"✅ Пользователь {target_id} заблокирован.\nПричина: {reason}",
        reply_markup=kb_back(f"adm_user:{target_id}")
    )
    await safe_send(target_id,
        f"🚫 <b>Ваш аккаунт заблокирован</b>\nПричина: {reason}",
        parse_mode="HTML"
    )
    log_action(message.from_user.id, "ban_user", f"target={target_id}, reason={reason}")


# ─── НАЗНАЧИТЬ / СНЯТЬ АДМИНИСТРАТОРА ─────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_toggle_admin:"))
async def cb_adm_toggle_admin(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])

    if target_id in ADMIN_IDS:
        await cb.answer("❌ Нельзя изменить статус главного администратора", show_alert=True)
        return

    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE users SET is_admin = CASE WHEN is_admin=1 THEN 0 ELSE 1 END WHERE id=?", (target_id,))
    c.execute("SELECT is_admin FROM users WHERE id=?", (target_id,))
    new_val = c.fetchone()["is_admin"]
    conn.commit()
    conn.close()

    status_text = "назначен администратором" if new_val else "снят с должности администратора"
    await cb.answer(f"✅ Пользователь {status_text}")
    log_action(cb.from_user.id, "toggle_admin", f"target={target_id}, is_admin={new_val}")
    # ИСПРАВЛЕНО: используем вспомогательную функцию
    await _show_user_profile(cb, target_id)


# ─── ЗАМЕТКА К ПОЛЬЗОВАТЕЛЮ ───────────────────────────────────────────────────

@dp.callback_query(F.data.startswith("adm_user_note:"))
async def cb_adm_user_note(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.user_note)
    await state.update_data(note_target_id=target_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_user:{target_id}"))
    await cb.message.edit_text(
        f"📝 <b>Заметка к пользователю {target_id}</b>\n\nВведите текст заметки:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )

@dp.message(AdminStates.user_note)
async def msg_adm_user_note(message: types.Message, state: FSMContext):
    data      = await state.get_data()
    target_id = data.get("note_target_id")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE users SET notes=? WHERE id=?", (message.text.strip(), target_id))
    conn.commit()
    conn.close()
 
    await message.answer(
        "✅ Заметка сохранена",
        reply_markup=kb_back(f"adm_user:{target_id}")
    )
    log_action(message.from_user.id, "user_note", f"target={target_id}")
 
 
# ─── НАПИСАТЬ ПОЛЬЗОВАТЕЛЮ ────────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_msg_user:"))
async def cb_adm_msg_user(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    target_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.broadcast_text)
    await state.update_data(msg_target_id=target_id, broadcast_mode="single")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_user:{target_id}"))
    await cb.message.edit_text(
        f"✉️ <b>Сообщение пользователю {target_id}</b>\n\nВведите текст:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
 
 
# ─── ЗАКАЗЫ ПОЛЬЗОВАТЕЛЯ (ADMIN) ──────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_user_orders:"))
async def cb_adm_user_orders(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    parts     = cb.data.split(":")
    target_id = int(parts[1])
    page      = int(parts[2]) if len(parts) > 2 else 1
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (target_id,))
    all_orders = c.fetchall()
    conn.close()
 
    if not all_orders:
        await cb.message.edit_text(
            "📭 У пользователя нет заказов",
            reply_markup=kb_back(f"adm_user:{target_id}")
        )
        return
 
    orders, cur_page, total_pages = paginate(all_orders, page, ORDERS_PER_PAGE)
 
    status_icons = {
        "pending":   "⏳",
        "paid":      "✅",
        "completed": "📦",
        "cancelled": "❌",
        "refunded":  "💸"
    }
 
    builder = InlineKeyboardBuilder()
    for o in orders:
        icon = status_icons.get(o["status"], "❓")
        date = o["created_at"][:10] if o["created_at"] else "—"
        builder.row(InlineKeyboardButton(
            text=f"{icon} #{o['id']} | {format_price(o['total_price'])} | {date}",
            callback_data=f"adm_order:{o['id']}"
        ))
 
    nav = []
    if cur_page > 1:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"adm_user_orders:{target_id}:{cur_page-1}"))
    nav.append(InlineKeyboardButton(text=f"{cur_page}/{total_pages}", callback_data="noop"))
    if cur_page < total_pages:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"adm_user_orders:{target_id}:{cur_page+1}"))
    if nav:
        builder.row(*nav)
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data=f"adm_user:{target_id}"))
 
    await cb.message.edit_text(
        f"📦 <b>Заказы пользователя {target_id}</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
 
 
# ─── ПРОСМОТР ЗАКАЗА (ADMIN) ──────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_order:"))
async def cb_adm_order(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    order_id = int(cb.data.split(":")[1])
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT o.*, u.full_name, u.username
        FROM orders o JOIN users u ON o.user_id = u.id
        WHERE o.id=?
    """, (order_id,))
    order = c.fetchone()
 
    if not order:
        await cb.answer("Заказ не найден", show_alert=True)
        conn.close()
        return
 
    c.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = c.fetchall()
    conn.close()
 
    status_labels = {
        "pending":   "⏳ Ожидает оплаты",
        "paid":      "✅ Оплачен",
        "completed": "📦 Выполнен",
        "cancelled": "❌ Отменён",
        "refunded":  "💸 Возврат"
    }
 
    user_name = order["full_name"] or order["username"] or str(order["user_id"])
    text = (
        f"🛒 <b>ЗАКАЗ #{order_id}</b>\n\n"
        f"👤 Покупатель: {user_name} (ID: <code>{order['user_id']}</code>)\n"
        f"📊 Статус: <b>{status_labels.get(order['status'], order['status'])}</b>\n"
        f"📅 Создан: {format_date(order['created_at'])}\n"
        f"💳 Оплата: {order['payment_method']}\n"
    )
    if order["paid_at"]:
        text += f"✅ Оплачен: {format_date(order['paid_at'])}\n"
    if order["completed_at"]:
        text += f"📦 Выполнен: {format_date(order['completed_at'])}\n"
    if order["cancelled_at"]:
        text += f"❌ Отменён: {format_date(order['cancelled_at'])}\n"
 
    text += "\n<b>Состав:</b>\n"
    for item in items:
        text += f"• {item['product_name']} × {item['quantity']} = {format_price(item['price'] * item['quantity'])}\n"
 
    if order["discount"] and order["discount"] > 0:
        text += f"\n🎟 Скидка: -{format_price(order['discount'])}"
    text += f"\n💰 Итого: <b>{format_price(order['total_price'])}</b>"
 
    if order["admin_note"]:
        text += f"\n📝 Заметка: {order['admin_note']}"
 
    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=kb_admin_order_actions(order_id, order["status"])
    )
 
 
@dp.callback_query(F.data.startswith("adm_orders:"))
async def cb_adm_orders(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM orders ORDER BY id DESC")
    all_orders = c.fetchall()
    conn.close()
 
    if not all_orders:
        await cb.message.edit_text("📭 Заказов нет", reply_markup=kb_back("admin_panel"))
        return
 
    orders, cur_page, total_pages = paginate(all_orders, page, ORDERS_PER_PAGE)
    await cb.message.edit_text(
        f"🛒 <b>ЗАКАЗЫ</b> (стр. {cur_page}/{total_pages}, всего: {len(all_orders)})",
        parse_mode="HTML",
        reply_markup=kb_admin_orders(orders, cur_page, total_pages)
    )
 
 
@dp.callback_query(F.data.startswith("adm_order_done:"))
async def cb_adm_order_done(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    order_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("UPDATE orders SET status='completed', completed_at=? WHERE id=? AND status='paid'",
              (now_iso(), order_id))
    c.execute("SELECT user_id, total_price FROM orders WHERE id=?", (order_id,))
    order = c.fetchone()
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Заказ отмечен выполненным")
 
    if order:
        await deliver_digital_keys(order_id, order["user_id"])
        await safe_send(
            order["user_id"],
            f"📦 <b>Ваш заказ #{order_id} выполнен!</b>\n\nСпасибо за покупку! 🎉",
            parse_mode="HTML"
        )
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT o.*, u.full_name, u.username FROM orders o JOIN users u ON o.user_id=u.id WHERE o.id=?
    """, (order_id,))
    order_full = c.fetchone()
    c.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = c.fetchall()
    conn.close()
 
    if order_full:
        status_labels = {"pending":"⏳ Ожидает оплаты","paid":"✅ Оплачен","completed":"📦 Выполнен","cancelled":"❌ Отменён","refunded":"💸 Возврат"}
        user_name = order_full["full_name"] or order_full["username"] or str(order_full["user_id"])
        text = (
            f"🛒 <b>ЗАКАЗ #{order_id}</b>\n\n"
            f"👤 Покупатель: {user_name} (ID: <code>{order_full['user_id']}</code>)\n"
            f"📊 Статус: <b>{status_labels.get(order_full['status'], order_full['status'])}</b>\n"
            f"📅 Создан: {format_date(order_full['created_at'])}\n"
            f"💳 Оплата: {order_full['payment_method']}\n"
        )
        if order_full["paid_at"]:
            text += f"✅ Оплачен: {format_date(order_full['paid_at'])}\n"
        if order_full["completed_at"]:
            text += f"📦 Выполнен: {format_date(order_full['completed_at'])}\n"
        text += "\n<b>Состав:</b>\n"
        for item in items:
            text += f"• {item['product_name']} × {item['quantity']} = {format_price(item['price'] * item['quantity'])}\n"
        if order_full["discount"] and order_full["discount"] > 0:
            text += f"\n🎟 Скидка: -{format_price(order_full['discount'])}"
        text += f"\n💰 Итого: <b>{format_price(order_full['total_price'])}</b>"
        if order_full["admin_note"]:
            text += f"\n📝 Заметка: {order_full['admin_note']}"
        await cb.message.edit_text(text, parse_mode="HTML", reply_markup=kb_admin_order_actions(order_id, order_full["status"]))
 
 
@dp.callback_query(F.data.startswith("adm_order_cancel:"))
async def cb_adm_order_cancel(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    order_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=?", (order_id,))
    order    = c.fetchone()
 
    if not order or order["status"] not in ("pending", "paid"):
        await cb.answer("❌ Нельзя отменить этот заказ", show_alert=True)
        conn.close()
        return
 
    c.execute("UPDATE orders SET status='cancelled', cancelled_at=? WHERE id=?", (now_iso(), order_id))
 
    if order["status"] == "paid" and order["payment_method"] == "balance":
        c.execute("UPDATE users SET balance=balance+? WHERE id=?",
                  (order["total_price"], order["user_id"]))
 
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Заказ отменён")
    await safe_send(
        order["user_id"],
        f"❌ <b>Заказ #{order_id} отменён администратором</b>",
        parse_mode="HTML"
    )
    await cb.message.edit_text(
        f"✅ Заказ #{order_id} отменён",
        reply_markup=kb_back("adm_orders:1")
    )
    log_action(cb.from_user.id, "admin_cancel_order", str(order_id))
 
 
@dp.callback_query(F.data.startswith("adm_order_refund:"))
async def cb_adm_order_refund(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    order_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("SELECT * FROM orders WHERE id=? AND status='paid'", (order_id,))
    order    = c.fetchone()
 
    if not order:
        await cb.answer("❌ Заказ не найден или не оплачен", show_alert=True)
        conn.close()
        return
 
    c.execute("UPDATE orders SET status='refunded' WHERE id=?", (order_id,))
    c.execute("UPDATE users SET balance=balance+?, total_spent=MAX(0,total_spent-?) WHERE id=?",
              (order["total_price"], order["total_price"], order["user_id"]))
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Возврат оформлен")
    await safe_send(
        order["user_id"],
        f"💸 <b>Возврат по заказу #{order_id}</b>\n\n"
        f"На ваш баланс возвращено <b>{format_price(order['total_price'])}</b>",
        parse_mode="HTML"
    )
    await cb.message.edit_text(
        f"✅ Возврат {format_price(order['total_price'])} оформлен для пользователя {order['user_id']}",
        reply_markup=kb_back("adm_orders:1")
    )
    log_action(cb.from_user.id, "order_refund", str(order_id))
 
 
@dp.callback_query(F.data.startswith("adm_order_note:"))
async def cb_adm_order_note(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    order_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.order_note)
    await state.update_data(note_order_id=order_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_order:{order_id}"))
    await cb.message.edit_text("📝 Введите заметку к заказу:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.order_note)
async def msg_adm_order_note(message: types.Message, state: FSMContext):
    data     = await state.get_data()
    order_id = data.get("note_order_id")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE orders SET admin_note=? WHERE id=?", (message.text.strip(), order_id))
    conn.commit()
    conn.close()
 
    await message.answer("✅ Заметка сохранена", reply_markup=kb_back(f"adm_order:{order_id}"))
 
 
# ─── МАНИБЭКИ (ADMIN) ─────────────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_mbacks:"))
async def cb_adm_mbacks(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM moneybacks ORDER BY created_at DESC")
    all_mbs = c.fetchall()
    conn.close()
 
    if not all_mbs:
        await cb.message.edit_text("💸 Запросов манибэка нет", reply_markup=kb_back("admin_panel"))
        return
 
    mbs, cur_page, total_pages = paginate(all_mbs, page, 8)
    await cb.message.edit_text(
        f"💸 <b>МАНИБЭКИ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=kb_admin_moneybacks(mbs, cur_page, total_pages)
    )
 
 
@dp.callback_query(F.data.startswith("adm_mback:"))
async def cb_adm_mback(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    mb_id = int(cb.data.split(":")[1])
    conn  = get_conn()
    c     = conn.cursor()
    c.execute("""
        SELECT m.*, u.full_name, u.username
        FROM moneybacks m JOIN users u ON m.user_id=u.id
        WHERE m.id=?
    """, (mb_id,))
    mb = c.fetchone()
    conn.close()
 
    if not mb:
        await cb.answer("Запрос не найден", show_alert=True)
        return
 
    status_labels = {"pending": "⏳ На рассмотрении", "approved": "✅ Одобрен", "rejected": "❌ Отклонён"}
    user_name = mb["full_name"] or mb["username"] or str(mb["user_id"])
 
    text = (
        f"💸 <b>МАНИБЭК #{mb_id}</b>\n\n"
        f"👤 Пользователь: {user_name} (ID: <code>{mb['user_id']}</code>)\n"
        f"📦 Заказ: #{mb['order_id'] or '—'}\n"
        f"💰 Сумма: <b>{format_price(mb['amount'])}</b>\n"
        f"📊 Статус: {status_labels.get(mb['status'], mb['status'])}\n"
        f"📝 Причина: {mb['reason'] or '—'}\n"
        f"📅 Создан: {format_date(mb['created_at'])}\n"
    )
    if mb["admin_note"]:
        text += f"💬 Заметка: {mb['admin_note']}\n"
    if mb["processed_at"]:
        text += f"🕐 Обработан: {format_date(mb['processed_at'])}\n"
 
    builder = InlineKeyboardBuilder()
    if mb["status"] == "pending":
        builder.row(
            InlineKeyboardButton(text="✅ Одобрить",  callback_data=f"adm_mback_approve:{mb_id}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"adm_mback_reject:{mb_id}")
        )
    builder.row(InlineKeyboardButton(text="📝 Заметка",  callback_data=f"adm_mback_note:{mb_id}"))
    builder.row(InlineKeyboardButton(text="◀️ Назад",    callback_data="adm_mbacks:1"))
 
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
 
 
@dp.callback_query(F.data.startswith("adm_mback_approve:"))
async def cb_adm_mback_approve(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    mb_id = int(cb.data.split(":")[1])
    conn  = get_conn()
    c     = conn.cursor()
    c.execute("SELECT * FROM moneybacks WHERE id=? AND status='pending'", (mb_id,))
    mb = c.fetchone()
 
    if not mb:
        await cb.answer("❌ Запрос не найден или уже обработан", show_alert=True)
        conn.close()
        return
 
    c.execute("""
        UPDATE moneybacks SET status='approved', processed_at=?, processed_by=? WHERE id=?
    """, (now_iso(), cb.from_user.id, mb_id))
    c.execute("UPDATE users SET balance=balance+? WHERE id=?", (mb["amount"], mb["user_id"]))
    c.execute("""
        INSERT INTO notifications (user_id, type, title, text, created_at)
        VALUES (?,?,?,?,?)
    """, (
        mb["user_id"], "moneyback",
        "💸 Манибэк одобрен!",
        f"Ваш запрос на возврат #{mb_id} одобрен. На баланс начислено {format_price(mb['amount'])}",
        now_iso()
    ))
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Манибэк одобрен, деньги зачислены на баланс")
    await safe_send(
        mb["user_id"],
        f"✅ <b>Манибэк одобрен!</b>\n\n"
        f"Запрос #{mb_id} одобрен.\n"
        f"На ваш баланс зачислено: <b>{format_price(mb['amount'])}</b>",
        parse_mode="HTML"
    )
    await cb.message.edit_text(
        f"✅ Манибэк #{mb_id} одобрен. Начислено {format_price(mb['amount'])}",
        reply_markup=kb_back("adm_mbacks:1")
    )
    log_action(cb.from_user.id, "approve_moneyback", str(mb_id))
 
 
@dp.callback_query(F.data.startswith("adm_mback_reject:"))
async def cb_adm_mback_reject(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    mb_id = int(cb.data.split(":")[1])
    conn  = get_conn()
    c     = conn.cursor()
    c.execute("UPDATE moneybacks SET status='rejected', processed_at=?, processed_by=? WHERE id=? AND status='pending'",
              (now_iso(), cb.from_user.id, mb_id))
    c.execute("SELECT user_id FROM moneybacks WHERE id=?", (mb_id,))
    mb = c.fetchone()
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Отклонено")
    if mb:
        await safe_send(
            mb["user_id"],
            f"❌ <b>Запрос манибэка #{mb_id} отклонён</b>\n\nЕсли у вас есть вопросы — обратитесь в поддержку.",
            parse_mode="HTML"
        )
    await cb.message.edit_text(
        f"❌ Манибэк #{mb_id} отклонён",
        reply_markup=kb_back("adm_mbacks:1")
    )
    log_action(cb.from_user.id, "reject_moneyback", str(mb_id))
 
 
@dp.callback_query(F.data.startswith("adm_mback_note:"))
async def cb_adm_mback_note(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    mb_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.moneyback_note)
    await state.update_data(note_mb_id=mb_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_mback:{mb_id}"))
    await cb.message.edit_text("📝 Введите заметку:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.moneyback_note)
async def msg_adm_moneyback_note(message: types.Message, state: FSMContext):
    data  = await state.get_data()
    mb_id = data.get("note_mb_id")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE moneybacks SET admin_note=? WHERE id=?", (message.text.strip(), mb_id))
    conn.commit()
    conn.close()
 
    await message.answer("✅ Заметка сохранена", reply_markup=kb_back(f"adm_mback:{mb_id}"))
 
 
# ─── ПРОМОКОДЫ (ADMIN) ────────────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_promos:"))
async def cb_adm_promos(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM promocodes ORDER BY created_at DESC")
    all_promos = c.fetchall()
    conn.close()
 
    if not all_promos:
        builder = InlineKeyboardBuilder()
        builder.row(InlineKeyboardButton(text="➕ Создать промокод", callback_data="adm_add_promo"))
        builder.row(InlineKeyboardButton(text="◀️ Назад",            callback_data="admin_panel"))
        await cb.message.edit_text("🎟 Промокодов нет", reply_markup=builder.as_markup())
        return
 
    promos, cur_page, total_pages = paginate(all_promos, page, 8)
    await cb.message.edit_text(
        f"🎟 <b>ПРОМОКОДЫ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=kb_admin_promos(promos, cur_page, total_pages)
    )
 
 
@dp.callback_query(F.data == "adm_add_promo")
async def cb_adm_add_promo(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.add_promo_code)
    suggested = generate_promo_code()
    builder   = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text=f"🎲 Авто: {suggested}", callback_data=f"adm_promo_auto:{suggested}"))
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_promos:1"))
    await cb.message.edit_text(
        "🎟 <b>Новый промокод</b>\n\nВведите код или выберите автоматический:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
 
 
@dp.callback_query(F.data.startswith("adm_promo_auto:"))
async def cb_adm_promo_auto(cb: CallbackQuery, state: FSMContext):
    code = cb.data.split(":")[1]
    await state.update_data(promo_code=code)
    await _ask_promo_type(cb, state)
 
 
@dp.message(AdminStates.add_promo_code)
async def msg_adm_add_promo_code(message: types.Message, state: FSMContext):
    code = message.text.strip().upper()
    if len(code) < 3 or len(code) > 20:
        await message.answer("❌ Код должен быть от 3 до 20 символов:")
        return
    await state.update_data(promo_code=code)
    await _ask_promo_type(message, state)
 
 
async def _ask_promo_type(event, state: FSMContext):
    await state.set_state(AdminStates.add_promo_type)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📉 Процент от суммы",    callback_data="adm_promo_type:percent"))
    builder.row(InlineKeyboardButton(text="💵 Фиксированная скидка", callback_data="adm_promo_type:fixed"))
    builder.row(InlineKeyboardButton(text="💰 Зачисление на баланс", callback_data="adm_promo_type:fixed_balance"))
    text   = "🎟 Выберите тип промокода:"
    markup = builder.as_markup()
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, reply_markup=markup)
    else:
        await event.answer(text, reply_markup=markup)
 
 
@dp.callback_query(F.data.startswith("adm_promo_type:"))
async def cb_adm_promo_type(cb: CallbackQuery, state: FSMContext):
    promo_type = cb.data.split(":")[1]
    await state.update_data(promo_type=promo_type)
    await state.set_state(AdminStates.add_promo_value)
 
    type_labels = {
        "percent":       "процент (например: 15 = 15%)",
        "fixed":         "сумму скидки (например: 5)",
        "fixed_balance": "сумму на баланс (например: 10)"
    }
    await cb.message.edit_text(
        f"💰 Введите {type_labels.get(promo_type, 'значение')}:",
        reply_markup=kb_back("adm_promos:1")
    )
 
 
@dp.message(AdminStates.add_promo_value)
async def msg_adm_promo_value(message: types.Message, state: FSMContext):
    try:
        value = float(message.text.strip().replace(",", "."))
        if value <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Некорректное значение. Введите число больше 0:")
        return
 
    await state.update_data(promo_value=value)
    await state.set_state(AdminStates.add_promo_min_order)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Без минимума", callback_data="adm_promo_min_skip"))
    await message.answer("💰 Введите минимальную сумму заказа для применения:", reply_markup=builder.as_markup())
 
 
@dp.callback_query(F.data == "adm_promo_min_skip")
async def cb_adm_promo_min_skip(cb: CallbackQuery, state: FSMContext):
    await state.update_data(promo_min_order=0)
    await state.set_state(AdminStates.add_promo_max_uses)
    await cb.message.edit_text("🔢 Введите максимальное количество использований:")
 
 
@dp.message(AdminStates.add_promo_min_order)
async def msg_adm_promo_min_order(message: types.Message, state: FSMContext):
    try:
        min_order = float(message.text.strip().replace(",", "."))
    except ValueError:
        await message.answer("❌ Введите число:")
        return
    await state.update_data(promo_min_order=min_order)
    await state.set_state(AdminStates.add_promo_max_uses)
    await message.answer("🔢 Введите максимальное количество использований:")
 
 
@dp.message(AdminStates.add_promo_max_uses)
async def msg_adm_promo_max_uses(message: types.Message, state: FSMContext):
    try:
        max_uses = int(message.text.strip())
        if max_uses <= 0:
            raise ValueError
    except ValueError:
        await message.answer("❌ Введите целое число больше 0:")
        return
 
    await state.update_data(promo_max_uses=max_uses)
    await state.set_state(AdminStates.add_promo_expires)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Без срока", callback_data="adm_promo_exp_skip"))
    await message.answer(
        "📅 Введите дату истечения (формат: ДД.ММ.ГГГГ) или пропустите:",
        reply_markup=builder.as_markup()
    )
 
 
@dp.callback_query(F.data == "adm_promo_exp_skip")
async def cb_adm_promo_exp_skip(cb: CallbackQuery, state: FSMContext):
    await state.update_data(promo_expires=None)
    await _save_new_promo(cb.from_user.id, cb, state)
 
 
@dp.message(AdminStates.add_promo_expires)
async def msg_adm_promo_expires(message: types.Message, state: FSMContext):
    try:
        dt = datetime.strptime(message.text.strip(), "%d.%m.%Y")
        expires = dt.isoformat()
    except ValueError:
        await message.answer("❌ Неверный формат даты. Используйте ДД.ММ.ГГГГ:")
        return
 
    await state.update_data(promo_expires=expires)
    await _save_new_promo(message.from_user.id, message, state)
 
 
async def _save_new_promo(admin_id: int, event, state: FSMContext):
    data = await state.get_data()
    await state.clear()
 
    code      = data.get("promo_code", generate_promo_code())
    p_type    = data.get("promo_type", "percent")
    value     = data.get("promo_value", 0)
    min_order = data.get("promo_min_order", 0)
    max_uses  = data.get("promo_max_uses", 1)
    expires   = data.get("promo_expires")
 
    conn = get_conn()
    c    = conn.cursor()
    try:
        c.execute("""
            INSERT INTO promocodes
            (code, discount_type, discount_value, min_order_amount, max_uses, expires_at, created_at)
            VALUES (?,?,?,?,?,?,?)
        """, (code, p_type, value, min_order, max_uses, expires, now_iso()))
        conn.commit()
        text = f"✅ <b>Промокод создан!</b>\n\n🎟 Код: <code>{code}</code>\n📊 Тип: {p_type}\n💰 Значение: {value}\n🔢 Использований: {max_uses}"
    except sqlite3.IntegrityError:
        text = f"❌ Промокод <code>{code}</code> уже существует"
    finally:
        conn.close()
 
    markup = kb_back("adm_promos:1")
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(text, parse_mode="HTML", reply_markup=markup)
 
    log_action(admin_id, "add_promo", code)
 
 
@dp.callback_query(F.data.startswith("adm_promo_edit:"))
async def cb_adm_promo_edit(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    promo_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("SELECT * FROM promocodes WHERE id=?", (promo_id,))
    p = c.fetchone()
    conn.close()
 
    if not p:
        await cb.answer("Промокод не найден", show_alert=True)
        return
 
    expires_str = format_date(p["expires_at"]) if p["expires_at"] else "Не ограничен"
    text = (
        f"🎟 <b>Промокод: {p['code']}</b>\n\n"
        f"📊 Тип: {p['discount_type']}\n"
        f"💰 Значение: {p['discount_value']}\n"
        f"🛒 Мин. заказ: {format_price(p['min_order_amount'])}\n"
        f"🔢 Использований: {p['used_count']}/{p['max_uses']}\n"
        f"📅 Действует до: {expires_str}\n"
        f"Статус: {'✅ Активен' if p['is_active'] else '❌ Отключён'}\n"
    )
    if p["description"]:
        text += f"📝 {p['description']}\n"
 
    builder = InlineKeyboardBuilder()
    toggle_text = "🔴 Отключить" if p["is_active"] else "🟢 Включить"
    builder.row(InlineKeyboardButton(text=toggle_text,   callback_data=f"adm_promo_toggle:{promo_id}"))
    builder.row(InlineKeyboardButton(text="🗑 Удалить",   callback_data=f"adm_promo_del:{promo_id}"))
    builder.row(InlineKeyboardButton(text="◀️ Назад",    callback_data="adm_promos:1"))
 
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
 
 
@dp.callback_query(F.data.startswith("adm_promo_toggle:"))
async def cb_adm_promo_toggle(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    promo_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("UPDATE promocodes SET is_active = CASE WHEN is_active=1 THEN 0 ELSE 1 END WHERE id=?", (promo_id,))
    conn.commit()
    conn.close()
    await cb.answer("✅ Статус изменён")
    # Показываем обновлённое состояние промокода напрямую
    conn2    = get_conn()
    c2       = conn2.cursor()
    c2.execute("SELECT * FROM promocodes WHERE id=?", (promo_id,))
    p        = c2.fetchone()
    conn2.close()

    if not p:
        await cb.message.edit_text("❌ Промокод не найден", reply_markup=kb_back("adm_promos:1"))
        return

    expires_str = format_date(p["expires_at"]) if p["expires_at"] else "Не ограничен"
    text = (
        f"🎟 <b>Промокод: {p['code']}</b>\n\n"
        f"📊 Тип: {p['discount_type']}\n"
        f"💰 Значение: {p['discount_value']}\n"
        f"🛒 Мин. заказ: {format_price(p['min_order_amount'])}\n"
        f"🔢 Использований: {p['used_count']}/{p['max_uses']}\n"
        f"📅 Действует до: {expires_str}\n"
        f"Статус: {'✅ Активен' if p['is_active'] else '❌ Отключён'}\n"
    )
    if p["description"]:
        text += f"📝 {p['description']}\n"

    builder2    = InlineKeyboardBuilder()
    toggle_text = "🔴 Отключить" if p["is_active"] else "🟢 Включить"
    builder2.row(InlineKeyboardButton(text=toggle_text,   callback_data=f"adm_promo_toggle:{promo_id}"))
    builder2.row(InlineKeyboardButton(text="🗑 Удалить",   callback_data=f"adm_promo_del:{promo_id}"))
    builder2.row(InlineKeyboardButton(text="◀️ Назад",    callback_data="adm_promos:1"))
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder2.as_markup())
 
 
@dp.callback_query(F.data.startswith("adm_promo_del:"))
async def cb_adm_promo_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    promo_id = int(cb.data.split(":")[1])
    conn     = get_conn()
    c        = conn.cursor()
    c.execute("DELETE FROM promocodes WHERE id=?", (promo_id,))
    conn.commit()
    conn.close()
    await cb.answer("✅ Удалено")
    await cb.message.edit_text("✅ Промокод удалён", reply_markup=kb_back("adm_promos:1"))
 
 
# ─── ТИКЕТЫ ПОДДЕРЖКИ (ADMIN) ─────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_tickets:"))
async def cb_adm_tickets(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM support_tickets ORDER BY created_at DESC")
    all_tickets = c.fetchall()
    conn.close()
 
    if not all_tickets:
        await cb.message.edit_text("📞 Обращений нет", reply_markup=kb_back("admin_panel"))
        return
 
    tickets, cur_page, total_pages = paginate(all_tickets, page, 8)
    await cb.message.edit_text(
        f"📞 <b>ОБРАЩЕНИЯ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=kb_admin_tickets(tickets, cur_page, total_pages)
    )
 
 
@dp.callback_query(F.data.startswith("adm_ticket:"))
async def cb_adm_ticket(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    ticket_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("""
        SELECT t.*, u.full_name, u.username
        FROM support_tickets t JOIN users u ON t.user_id=u.id
        WHERE t.id=?
    """, (ticket_id,))
    ticket = c.fetchone()
 
    if not ticket:
        await cb.answer("Тикет не найден", show_alert=True)
        conn.close()
        return
 
    c.execute("SELECT * FROM ticket_messages WHERE ticket_id=? ORDER BY created_at", (ticket_id,))
    messages = c.fetchall()
    conn.close()
 
    status_labels = {"open": "🟢 Открыт", "closed": "🔴 Закрыт", "answered": "🔵 Отвечен"}
    user_name = ticket["full_name"] or ticket["username"] or str(ticket["user_id"])
 
    text = (
        f"📋 <b>ТИКЕТ #{ticket_id}</b>\n"
        f"👤 Пользователь: {user_name} (ID: <code>{ticket['user_id']}</code>)\n"
        f"Тема: {ticket['subject']}\n"
        f"Статус: {status_labels.get(ticket['status'], ticket['status'])}\n"
        f"Дата: {format_date(ticket['created_at'])}\n\n"
        f"━━━━━━━━━━━━━━━━━━━━━\n"
    )
    for msg in messages[-15:]:
        sender = "⚙️ Поддержка" if msg["is_admin"] else "👤 Клиент"
        text  += f"{sender}: {msg['text']}\n<i>{format_date(msg['created_at'])}</i>\n\n"
 
    await cb.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=kb_admin_ticket_actions(ticket_id, ticket["status"], ticket["user_id"])
    )
 
 
@dp.callback_query(F.data.startswith("adm_ticket_reply:"))
async def cb_adm_ticket_reply(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    ticket_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.ticket_reply)
    await state.update_data(reply_ticket_id=ticket_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_ticket:{ticket_id}"))
    await cb.message.edit_text("✉️ Введите ответ пользователю:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.ticket_reply)
async def msg_adm_ticket_reply(message: types.Message, state: FSMContext):
    data      = await state.get_data()
    ticket_id = data.get("reply_ticket_id")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM support_tickets WHERE id=?", (ticket_id,))
    ticket = c.fetchone()
 
    if not ticket or ticket["status"] == "closed":
        await message.answer("❌ Тикет закрыт или не найден", reply_markup=kb_back("adm_tickets:1"))
        conn.close()
        return
 
    c.execute("""
        INSERT INTO ticket_messages (ticket_id, user_id, text, is_admin, created_at)
        VALUES (?,?,?,1,?)
    """, (ticket_id, message.from_user.id, message.text, now_iso()))
    c.execute("UPDATE support_tickets SET status='answered', updated_at=? WHERE id=?",
              (now_iso(), ticket_id))
    conn.commit()
    conn.close()
 
    await message.answer("✅ Ответ отправлен", reply_markup=kb_back(f"adm_ticket:{ticket_id}"))
    await safe_send(
        ticket["user_id"],
        f"💬 <b>Ответ по обращению #{ticket_id}</b>\n\n"
        f"<b>Поддержка:</b> {message.text}",
        parse_mode="HTML"
    )
    log_action(message.from_user.id, "ticket_reply", f"ticket={ticket_id}")
 
 
@dp.callback_query(F.data.startswith("adm_ticket_close:"))
async def cb_adm_ticket_close(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    ticket_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("UPDATE support_tickets SET status='closed', closed_at=?, updated_at=? WHERE id=?",
              (now_iso(), now_iso(), ticket_id))
    c.execute("SELECT user_id FROM support_tickets WHERE id=?", (ticket_id,))
    t = c.fetchone()
    conn.commit()
    conn.close()
 
    await cb.answer("✅ Тикет закрыт")
    if t:
        await safe_send(
            t["user_id"],
            f"✅ <b>Обращение #{ticket_id} закрыто</b>\n\nЕсли у вас остались вопросы — создайте новое обращение.",
            parse_mode="HTML"
        )
    await cb.message.edit_text(
        f"✅ Тикет #{ticket_id} закрыт",
        reply_markup=kb_back("adm_tickets:1")
    )
 
 
# ─── ОТЗЫВЫ (ADMIN) ───────────────────────────────────────────────────────────
 
@dp.callback_query(F.data.startswith("adm_reviews:"))
async def cb_adm_reviews(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    page = int(cb.data.split(":")[1])
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT * FROM reviews ORDER BY created_at DESC")
    all_reviews = c.fetchall()
    conn.close()
 
    if not all_reviews:
        await cb.message.edit_text("⭐ Отзывов нет", reply_markup=kb_back("admin_panel"))
        return
 
    reviews, cur_page, total_pages = paginate(all_reviews, page, 8)
    await cb.message.edit_text(
        f"⭐ <b>ОТЗЫВЫ</b> (стр. {cur_page}/{total_pages})",
        parse_mode="HTML",
        reply_markup=kb_admin_reviews(reviews, cur_page, total_pages)
    )
 
 
@dp.callback_query(F.data.startswith("adm_review:"))
async def cb_adm_review(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("""
        SELECT r.*, u.full_name, u.username, p.name as prod_name
        FROM reviews r
        JOIN users u ON r.user_id=u.id
        JOIN products p ON r.product_id=p.id
        WHERE r.id=?
    """, (review_id,))
    r = c.fetchone()
    conn.close()
 
    if not r:
        await cb.answer("Отзыв не найден", show_alert=True)
        return
 
    user_name = r["full_name"] or r["username"] or str(r["user_id"])
    text = (
        f"⭐ <b>ОТЗЫВ #{review_id}</b>\n\n"
        f"👤 Автор: {user_name}\n"
        f"📦 Товар: {r['prod_name']}\n"
        f"⭐ Оценка: {'⭐'*r['rating']} ({r['rating']}/5)\n"
        f"📝 Текст: {r['text'] or '—'}\n"
        f"📅 Дата: {format_date(r['created_at'])}\n"
        f"Статус: {'✅ Опубликован' if r['is_approved'] else '⏳ На проверке'}\n"
        f"Скрыт: {'Да' if r['is_hidden'] else 'Нет'}\n"
    )
    if r["admin_reply"]:
        text += f"💬 Ответ магазина: {r['admin_reply']}\n"
 
    builder = InlineKeyboardBuilder()
    if not r["is_approved"]:
        builder.row(InlineKeyboardButton(text="✅ Одобрить",  callback_data=f"adm_rev_approve:{review_id}"))
    if not r["is_hidden"]:
        builder.row(InlineKeyboardButton(text="🙈 Скрыть",   callback_data=f"adm_rev_hide:{review_id}"))
    else:
        builder.row(InlineKeyboardButton(text="👁 Показать",  callback_data=f"adm_rev_show:{review_id}"))
    builder.row(InlineKeyboardButton(text="✉️ Ответить",      callback_data=f"adm_rev_reply:{review_id}"))
    builder.row(InlineKeyboardButton(text="🗑 Удалить",        callback_data=f"adm_rev_del:{review_id}"))
    builder.row(InlineKeyboardButton(text="◀️ Назад",         callback_data="adm_reviews:1"))
 
    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())
 
 
@dp.callback_query(F.data.startswith("adm_rev_approve:"))
async def cb_adm_rev_approve(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("UPDATE reviews SET is_approved=1 WHERE id=?", (review_id,))
    c.execute("SELECT product_id FROM reviews WHERE id=?", (review_id,))
    r = c.fetchone()
    conn.commit()
    conn.close()
 
    if r:
        recalc_product_rating(r["product_id"])
 
    await cb.answer("✅ Отзыв одобрен")
    await _show_admin_review(cb, review_id)


@dp.callback_query(F.data.startswith("adm_rev_hide:"))
async def cb_adm_rev_hide(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("UPDATE reviews SET is_hidden=1 WHERE id=?", (review_id,))
    c.execute("SELECT product_id FROM reviews WHERE id=?", (review_id,))
    r = c.fetchone()
    conn.commit()
    conn.close()
    if r:
        recalc_product_rating(r["product_id"])
    await cb.answer("✅ Скрыт")
    await _show_admin_review(cb, review_id)


@dp.callback_query(F.data.startswith("adm_rev_show:"))
async def cb_adm_rev_show(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("UPDATE reviews SET is_hidden=0 WHERE id=?", (review_id,))
    c.execute("SELECT product_id FROM reviews WHERE id=?", (review_id,))
    r = c.fetchone()
    conn.commit()
    conn.close()
    if r:
        recalc_product_rating(r["product_id"])
    await cb.answer("✅ Показан")
    await _show_admin_review(cb, review_id)
 
 
async def _show_admin_review(cb: CallbackQuery, review_id: int):
    """Вспомогательная функция показа отзыва в админке."""
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT r.*, u.full_name, u.username, p.name as prod_name
        FROM reviews r
        JOIN users u ON r.user_id=u.id
        JOIN products p ON r.product_id=p.id
        WHERE r.id=?
    """, (review_id,))
    r = c.fetchone()
    conn.close()

    if not r:
        await cb.answer("Отзыв не найден", show_alert=True)
        return

    user_name = r["full_name"] or r["username"] or str(r["user_id"])
    text = (
        f"⭐ <b>ОТЗЫВ #{review_id}</b>\n\n"
        f"👤 Автор: {user_name}\n"
        f"📦 Товар: {r['prod_name']}\n"
        f"⭐ Оценка: {'⭐'*r['rating']} ({r['rating']}/5)\n"
        f"📝 Текст: {r['text'] or '—'}\n"
        f"📅 Дата: {format_date(r['created_at'])}\n"
        f"Статус: {'✅ Опубликован' if r['is_approved'] else '⏳ На проверке'}\n"
        f"Скрыт: {'Да' if r['is_hidden'] else 'Нет'}\n"
    )
    if r["admin_reply"]:
        text += f"💬 Ответ магазина: {r['admin_reply']}\n"

    builder = InlineKeyboardBuilder()
    if not r["is_approved"]:
        builder.row(InlineKeyboardButton(text="✅ Одобрить",  callback_data=f"adm_rev_approve:{review_id}"))
    if not r["is_hidden"]:
        builder.row(InlineKeyboardButton(text="🙈 Скрыть",   callback_data=f"adm_rev_hide:{review_id}"))
    else:
        builder.row(InlineKeyboardButton(text="👁 Показать",  callback_data=f"adm_rev_show:{review_id}"))
    builder.row(InlineKeyboardButton(text="✉️ Ответить",      callback_data=f"adm_rev_reply:{review_id}"))
    builder.row(InlineKeyboardButton(text="🗑 Удалить",        callback_data=f"adm_rev_del:{review_id}"))
    builder.row(InlineKeyboardButton(text="◀️ Назад",         callback_data="adm_reviews:1"))

    await cb.message.edit_text(text, parse_mode="HTML", reply_markup=builder.as_markup())


@dp.callback_query(F.data.startswith("adm_rev_del:"))
async def cb_adm_rev_del(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    conn      = get_conn()
    c         = conn.cursor()
    c.execute("SELECT product_id FROM reviews WHERE id=?", (review_id,))
    r = c.fetchone()
    c.execute("DELETE FROM reviews WHERE id=?", (review_id,))
    conn.commit()
    conn.close()
    if r:
        recalc_product_rating(r["product_id"])
    await cb.answer("✅ Удалён")
    await cb.message.edit_text("✅ Отзыв удалён", reply_markup=kb_back("adm_reviews:1"))
 
 
@dp.callback_query(F.data.startswith("adm_rev_reply:"))
async def cb_adm_rev_reply(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    review_id = int(cb.data.split(":")[1])
    await state.set_state(AdminStates.review_reply)
    await state.update_data(reply_review_id=review_id)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=f"adm_review:{review_id}"))
    await cb.message.edit_text("✉️ Введите ответ на отзыв:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.review_reply)
async def msg_adm_review_reply(message: types.Message, state: FSMContext):
    data      = await state.get_data()
    review_id = data.get("reply_review_id")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("UPDATE reviews SET admin_reply=? WHERE id=?", (message.text.strip(), review_id))
    conn.commit()
    conn.close()
 
    await message.answer("✅ Ответ сохранён", reply_markup=kb_back(f"adm_review:{review_id}"))
 
 
# ─── РАССЫЛКА ─────────────────────────────────────────────────────────────────
 
@dp.callback_query(F.data == "adm_broadcast")
async def cb_adm_broadcast(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.broadcast_text)
    await state.update_data(broadcast_mode="broadcast")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="admin_panel"))
    await cb.message.edit_text(
        "📢 <b>РАССЫЛКА</b>\n\nВведите текст сообщения (поддерживается HTML):",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
 
 
@dp.message(AdminStates.broadcast_text)
async def msg_adm_broadcast_text(message: types.Message, state: FSMContext):
    data = await state.get_data()
    mode = data.get("broadcast_mode", "broadcast")
 
    if mode == "single":
        # Одиночное сообщение пользователю
        target_id = data.get("msg_target_id")
        await state.clear()
        try:
            await bot.send_message(target_id, message.text, parse_mode="HTML")
            await message.answer(
                f"✅ Сообщение отправлено пользователю {target_id}",
                reply_markup=kb_back(f"adm_user:{target_id}")
            )
        except Exception as e:
            await message.answer(f"❌ Не удалось отправить: {e}", reply_markup=kb_back("admin_panel"))
        return
 
    await state.update_data(broadcast_text=message.text)
    await state.set_state(AdminStates.broadcast_photo)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⏭ Без фото", callback_data="adm_bc_no_photo"))
    builder.row(InlineKeyboardButton(text="❌ Отмена",   callback_data="admin_panel"))
    await message.answer("🖼 Прикрепите фото к рассылке (или пропустите):", reply_markup=builder.as_markup())
 
 
@dp.callback_query(F.data == "adm_bc_no_photo")
async def cb_adm_bc_no_photo(cb: CallbackQuery, state: FSMContext):
    await state.update_data(broadcast_photo="")
    await _show_broadcast_confirm(cb, state)
 
 
@dp.message(AdminStates.broadcast_photo, F.photo)
async def msg_adm_broadcast_photo(message: types.Message, state: FSMContext):
    await state.update_data(broadcast_photo=message.photo[-1].file_id)
    await _show_broadcast_confirm(message, state)
 
 
@dp.message(AdminStates.broadcast_photo)
async def msg_adm_broadcast_no_photo(message: types.Message, state: FSMContext):
    await message.answer("❌ Отправьте фото или нажмите «Без фото»")
 
 
async def _show_broadcast_confirm(event, state: FSMContext):
    data      = await state.get_data()
    bc_text   = data.get("broadcast_text", "")
    bc_photo  = data.get("broadcast_photo", "")
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT COUNT(*) as cnt FROM users WHERE is_banned=0")
    user_count = c.fetchone()["cnt"]
    conn.close()
 
    await state.set_state(AdminStates.broadcast_confirm)
 
    confirm_text = (
        f"📢 <b>Подтверждение рассылки</b>\n\n"
        f"👥 Получателей: <b>{user_count}</b>\n"
        f"🖼 Фото: {'Да' if bc_photo else 'Нет'}\n\n"
        f"<b>Текст:</b>\n{bc_text[:300]}{'...' if len(bc_text) > 300 else ''}\n\n"
        "Отправить рассылку?"
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✅ Отправить", callback_data="adm_bc_send"),
        InlineKeyboardButton(text="❌ Отмена",    callback_data="admin_panel")
    )
    markup = builder.as_markup()
 
    if isinstance(event, CallbackQuery):
        await event.message.edit_text(confirm_text, parse_mode="HTML", reply_markup=markup)
    else:
        await event.answer(confirm_text, parse_mode="HTML", reply_markup=markup)
 
 
@dp.callback_query(F.data == "adm_bc_send")
async def cb_adm_bc_send(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    data     = await state.get_data()
    bc_text  = data.get("broadcast_text", "")
    bc_photo = data.get("broadcast_photo", "")
    await state.clear()
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT id FROM users WHERE is_banned=0")
    users = c.fetchall()
    conn.close()
 
    await cb.message.edit_text(
        f"⏳ <b>Рассылка началась...</b>\n\nПолучателей: {len(users)}",
        parse_mode="HTML"
    )
 
    sent_count   = 0
    failed_count = 0
 
    for user in users:
        try:
            if bc_photo:
                await bot.send_photo(
                    chat_id=user["id"],
                    photo=bc_photo,
                    caption=bc_text,
                    parse_mode="HTML"
                )
            else:
                await bot.send_message(
                    chat_id=user["id"],
                    text=bc_text,
                    parse_mode="HTML"
                )
            sent_count += 1
        except Exception:
            failed_count += 1
        await asyncio.sleep(0.05)
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        INSERT INTO broadcasts (admin_id, text, photo_id, sent_count, failed_count, status, created_at, sent_at)
        VALUES (?,?,?,?,?,'sent',?,?)
    """, (cb.from_user.id, bc_text, bc_photo, sent_count, failed_count, now_iso(), now_iso()))
    conn.commit()
    conn.close()
 
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="◀️ Назад", callback_data="admin_panel"))
    await cb.message.edit_text(
        f"✅ <b>Рассылка завершена!</b>\n\n"
        f"📤 Отправлено: <b>{sent_count}</b>\n"
        f"❌ Ошибок: <b>{failed_count}</b>",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
    log_action(cb.from_user.id, "broadcast", f"sent={sent_count}, failed={failed_count}")
 
 
# ─── НАСТРОЙКИ МАГАЗИНА (ADMIN) ───────────────────────────────────────────────
 
@dp.callback_query(F.data == "adm_settings")
async def cb_adm_settings(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await cb.message.edit_text(
        "⚙️ <b>НАСТРОЙКИ МАГАЗИНА</b>",
        parse_mode="HTML",
        reply_markup=kb_admin_settings()
    )
 
 
@dp.callback_query(F.data == "adm_toggle_shop")
async def cb_adm_toggle_shop(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    current = get_setting("shop_is_open", "1")
    new_val = "0" if current == "1" else "1"
    set_setting("shop_is_open", new_val)
    status = "открыт ✅" if new_val == "1" else "закрыт 🔒"
    await cb.answer(f"Магазин {status}")
    await cb.message.edit_text(
        "⚙️ <b>НАСТРОЙКИ МАГАЗИНА</b>",
        parse_mode="HTML",
        reply_markup=kb_admin_settings()
    )
 
 
@dp.callback_query(F.data == "adm_toggle_reviews_mod")
async def cb_adm_toggle_reviews_mod(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    current = get_setting("reviews_moderation", "1")
    set_setting("reviews_moderation", "0" if current == "1" else "1")
    await cb.answer("✅ Настройка изменена")
    await cb.message.edit_text(
        "⚙️ <b>НАСТРОЙКИ МАГАЗИНА</b>",
        parse_mode="HTML",
        reply_markup=kb_admin_settings()
    )
 
 
@dp.callback_query(F.data == "adm_toggle_referral")
async def cb_adm_toggle_referral(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    current = get_setting("referral_enabled", "1")
    set_setting("referral_enabled", "0" if current == "1" else "1")
    await cb.answer("✅ Настройка изменена")
    await cb.message.edit_text(
        "⚙️ <b>НАСТРОЙКИ МАГАЗИНА</b>",
        parse_mode="HTML",
        reply_markup=kb_admin_settings()
    )
 
 
@dp.callback_query(F.data == "adm_set_welcome")
async def cb_adm_set_welcome(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.set_welcome_text)
    current = get_setting("shop_welcome", "")
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_settings"))
    await cb.message.edit_text(
        f"✏️ <b>Приветственное сообщение</b>\n\nТекущее:\n<i>{current}</i>\n\nВведите новое:",
        parse_mode="HTML",
        reply_markup=builder.as_markup()
    )
 
 
@dp.message(AdminStates.set_welcome_text)
async def msg_adm_set_welcome(message: types.Message, state: FSMContext):
    await state.clear()
    set_setting("shop_welcome", message.text.strip())
    await message.answer("✅ Приветствие обновлено", reply_markup=kb_back("adm_settings"))
 
 
@dp.callback_query(F.data == "adm_set_name")
async def cb_adm_set_name(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.set_shop_name)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_settings"))
    await cb.message.edit_text("✏️ Введите новое название магазина:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.set_shop_name)
async def msg_adm_set_name(message: types.Message, state: FSMContext):
    await state.clear()
    set_setting("shop_name", message.text.strip())
    await message.answer("✅ Название магазина обновлено", reply_markup=kb_back("adm_settings"))
 
 
@dp.callback_query(F.data == "adm_set_delivery")
async def cb_adm_set_delivery(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.set_delivery_info)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_settings"))
    await cb.message.edit_text("✏️ Введите информацию о доставке:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.set_delivery_info)
async def msg_adm_set_delivery(message: types.Message, state: FSMContext):
    await state.clear()
    set_setting("delivery_info", message.text.strip())
    await message.answer("✅ Инфо о доставке обновлено", reply_markup=kb_back("adm_settings"))
 
 
@dp.callback_query(F.data == "adm_set_support_time")
async def cb_adm_set_support_time(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.set_support_time)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_settings"))
    await cb.message.edit_text("✏️ Введите время ответа поддержки (например: До 24 часов):", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.set_support_time)
async def msg_adm_set_support_time(message: types.Message, state: FSMContext):
    await state.clear()
    set_setting("support_answer_time", message.text.strip())
    await message.answer("✅ Время ответа обновлено", reply_markup=kb_back("adm_settings"))
 
 
@dp.callback_query(F.data == "adm_set_closed")
async def cb_adm_set_closed(cb: CallbackQuery, state: FSMContext):
    if not is_admin(cb.from_user.id):
        return
    await state.set_state(AdminStates.set_closed_msg)
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data="adm_settings"))
    await cb.message.edit_text("✏️ Введите сообщение при закрытом магазине:", reply_markup=builder.as_markup())
 
 
@dp.message(AdminStates.set_closed_msg)
async def msg_adm_set_closed(message: types.Message, state: FSMContext):
    await state.clear()
    set_setting("shop_closed_msg", message.text.strip())
    await message.answer("✅ Сообщение обновлено", reply_markup=kb_back("adm_settings"))
 
 
# ─── ЭКСПОРТ CSV ──────────────────────────────────────────────────────────────
 
@dp.callback_query(F.data == "adm_export_users")
async def cb_adm_export_users(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await cb.answer("⏳ Генерируем файл...")
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("SELECT id, username, full_name, balance, total_spent, total_orders, referral_count, referral_earned, is_banned, registered_at, last_active FROM users ORDER BY id")
    users = c.fetchall()
    conn.close()
 
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Username", "Имя", "Баланс", "Потрачено", "Заказов", "Рефералов", "Реф. заработок", "Заблокирован", "Регистрация", "Активность"])
    for u in users:
        writer.writerow([
            u["id"], u["username"], u["full_name"],
            u["balance"], u["total_spent"], u["total_orders"],
            u["referral_count"], u["referral_earned"],
            "Да" if u["is_banned"] else "Нет",
            u["registered_at"][:19] if u["registered_at"] else "",
            u["last_active"][:19] if u["last_active"] else ""
        ])
 
    csv_bytes = output.getvalue().encode("utf-8-sig")
    filename  = f"users_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
 
    await cb.message.answer_document(
        document=BufferedInputFile(csv_bytes, filename=filename),
        caption=f"📤 Экспорт пользователей\n👥 Всего: {len(users)}"
    )
    log_action(cb.from_user.id, "export_users", f"count={len(users)}")
 
 
@dp.callback_query(F.data == "adm_export_orders")
async def cb_adm_export_orders(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await cb.answer("⏳ Генерируем файл...")
 
    conn = get_conn()
    c    = conn.cursor()
    c.execute("""
        SELECT o.id, o.user_id, u.username, u.full_name,
               o.total_price, o.discount, o.promo_code, o.payment_method,
               o.status, o.created_at, o.paid_at, o.completed_at
        FROM orders o JOIN users u ON o.user_id=u.id
        ORDER BY o.id DESC
    """)
    orders = c.fetchall()
    conn.close()
 
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "UserID", "Username", "Имя", "Сумма", "Скидка", "Промокод", "Оплата", "Статус", "Создан", "Оплачен", "Выполнен"])
    for o in orders:
        writer.writerow([
            o["id"], o["user_id"], o["username"], o["full_name"],
            o["total_price"], o["discount"], o["promo_code"], o["payment_method"],
            o["status"],
            o["created_at"][:19] if o["created_at"] else "",
            o["paid_at"][:19] if o["paid_at"] else "",
            o["completed_at"][:19] if o["completed_at"] else ""
        ])
 
    csv_bytes = output.getvalue().encode("utf-8-sig")
    filename  = f"orders_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
 
    await cb.message.answer_document(
        document=BufferedInputFile(csv_bytes, filename=filename),
        caption=f"📤 Экспорт заказов\n🛒 Всего: {len(orders)}"
    )
    log_action(cb.from_user.id, "export_orders", f"count={len(orders)}")
 
 
# ─── БЭКАП БАЗЫ ДАННЫХ ────────────────────────────────────────────────────────
 
@dp.callback_query(F.data == "adm_backup")
async def cb_adm_backup(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        return
    await cb.answer("⏳ Создаём бэкап...")
 
    backup_name = f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
    backup_path = os.path.join(BACKUP_DIR, backup_name)
 
    try:
        import shutil
        shutil.copy2(DB_PATH, backup_path)
 
        with open(backup_path, "rb") as f:
            data = f.read()
 
        conn = get_conn()
        c    = conn.cursor()
        c.execute("SELECT COUNT(*) as cnt FROM users")
        users_cnt = c.fetchone()["cnt"]
        c.execute("SELECT COUNT(*) as cnt FROM orders")
        orders_cnt = c.fetchone()["cnt"]
        c.execute("SELECT COUNT(*) as cnt FROM products")
        prods_cnt = c.fetchone()["cnt"]
        conn.close()
 
        size_kb = len(data) // 1024
 
        await cb.message.answer_document(
            document=BufferedInputFile(data, filename=backup_name),
            caption=(
                f"💾 <b>Бэкап базы данных</b>\n\n"
                f"📅 Дата: {format_date(now_iso())}\n"
                f"📦 Размер: {size_kb} КБ\n"
                f"👥 Пользователей: {users_cnt}\n"
                f"🛒 Заказов: {orders_cnt}\n"
                f"📦 Товаров: {prods_cnt}"
            ),
            parse_mode="HTML"
        )
        log_action(cb.from_user.id, "backup", backup_name)
 
    except Exception as e:
        await cb.message.answer(
            f"❌ Ошибка создания бэкапа: {e}",
            reply_markup=kb_back("admin_panel")
        )
 
 
# ─── ПЛАНИРОВЩИК ЗАДАЧ ────────────────────────────────────────────────────────
 
async def scheduler():
    """Фоновые задачи: проверка истёкших заказов, очистка логов."""
    while True:
        try:
            # Отмена заказов старше 2 часов без оплаты
            conn = get_conn()
            c    = conn.cursor()
            c.execute("""
                UPDATE orders SET status='cancelled', cancelled_at=?
                WHERE status='pending'
                  AND created_at < datetime('now', '-2 hours')
            """, (now_iso(),))
            cancelled = c.rowcount
 
            # Очистка старых логов (старше 30 дней)
            c.execute("DELETE FROM action_logs WHERE created_at < datetime('now', '-30 days')")
            deleted_logs = c.rowcount
 
            conn.commit()
            conn.close()
 
            if cancelled > 0:
                logger.info(f"🕐 Планировщик: отменено {cancelled} просроченных заказов")
            if deleted_logs > 0:
                logger.info(f"🗑 Планировщик: удалено {deleted_logs} старых записей логов")
 
        except Exception as e:
            logger.error(f"Ошибка планировщика: {e}")
 
        await asyncio.sleep(3600)  # Запускать каждый час
 
 
# ─── ОБРАБОТЧИК НЕИЗВЕСТНЫХ CALLBACK ──────────────────────────────────────────
 
@dp.callback_query()
async def cb_unknown(cb: CallbackQuery):
    """Ловим необработанные колбэки и тихо игнорируем."""
    logger.warning(f"Необработанный callback: {cb.data} от {cb.from_user.id}")
    await cb.answer()
 
 
# ─── ОБРАБОТЧИК НЕИЗВЕСТНЫХ СООБЩЕНИЙ ────────────────────────────────────────
 
@dp.message()
async def msg_unknown(message: types.Message, state: FSMContext):
    """Любое необработанное сообщение — отправляем в меню."""
    current_state = await state.get_state()
    if current_state is not None:
        return  # Если в FSM-состоянии — не мешаем
 
    register_user(message.from_user)
    await message.answer(
        text_main_menu(message.from_user),
        parse_mode="HTML",
        reply_markup=kb_main_menu(message.from_user.id)
    )
 
 
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║                              ЗАПУСК БОТА                                                                  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝
 
async def on_startup():
    init_db()
    # Удаляем вебхук перед запуском polling, чтобы избежать конфликта
    webhook_info = await bot.get_webhook_info()
    if webhook_info.url:
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("🔧 Вебхук удалён, переключаемся на polling")
    bot_info = await bot.get_me()
    logger.info(f"🚀 Бот @{bot_info.username} запущен!")
    logger.info(f"👑 Администраторы: {ADMIN_IDS}")

 
 
async def main():
    await on_startup()
    asyncio.create_task(scheduler())
    await dp.start_polling(bot, skip_updates=True)
 
 
if __name__ == "__main__":
    asyncio.run(main())
