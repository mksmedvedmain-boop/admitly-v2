"""Telegram-бот Admitly: приветствие, описание сервиса и ссылка на сайт.

Бот работает ВНУТРИ веб-сервиса на Render: при старте приложения поднимается
фоновый поток с long polling к официальному Bot API. Отдельный процесс,
воркер или ручной запуск на компьютере не нужны — достаточно переменной
окружения TELEGRAM_BOT_TOKEN.

Почему long polling, а не webhook: webhook требует публичный HTTPS-адрес и
отдельную ручку, которую Telegram будет дёргать; на free-плане Render сервис
засыпает, и пропущенные апдейты теряются. Long polling сам забирает
накопившиеся сообщения после пробуждения, поэтому /start доходит даже на
холодном старте.

Зависимостей нет: только стандартная библиотека (urllib), чтобы не тянуть
SDK и не увеличивать время сборки на Render.

ВАЖНО: токен бота читается ТОЛЬКО из переменной окружения TELEGRAM_BOT_TOKEN
и никогда не логируется и не отдаётся на фронтенд.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Callable

log = logging.getLogger("admitly.telegram_bot")

API_ROOT = "https://api.telegram.org/bot{token}/{method}"
DEFAULT_SITE_URL = "https://admitly-v2.onrender.com"

# Пауза перед повтором после сетевой ошибки (секунды), с ростом до потолка.
_RETRY_MIN = 3
_RETRY_MAX = 60

_stop_event = threading.Event()
_thread: threading.Thread | None = None


class TelegramBotError(Exception):
    """Ошибка Bot API: сеть, HTTP-код или ok=false в ответе."""


# ---------------------------------------------------------------- настройки
def bot_token() -> str:
    """Токен бота из окружения (пустая строка, если не настроен)."""
    return (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()


def site_url() -> str:
    """Публичный адрес сайта — для ссылок в сообщениях бота."""
    url = (os.environ.get("TELEGRAM_SITE_URL") or "").strip() or DEFAULT_SITE_URL
    return url.rstrip("/")


def support_chat_id() -> str:
    """Куда присылать обращения в поддержку (id чата владельца).

    Задаётся переменной окружения SUPPORT_CHAT_ID на Render. Пустая строка —
    поддержка не настроена: сообщения всё равно сохраняются в БД, но в Telegram
    не пересылаются.
    """
    return (os.environ.get("SUPPORT_CHAT_ID") or "").strip()


def bot_username() -> str:
    return (os.environ.get("TELEGRAM_BOT_USERNAME") or "").strip().lstrip("@")


def bot_id() -> str:
    """Публичный числовой id бота (нужен Login Widget на фронтенде).

    Берётся из TELEGRAM_BOT_ID, иначе — из префикса токена до «:».
    Это НЕ секрет: id бота виден в ссылке t.me и в самом виджете, в отличие
    от токена. Если ни того, ни другого нет — пустая строка (вход выключен).
    """
    explicit = (os.environ.get("TELEGRAM_BOT_ID") or "").strip()
    if explicit:
        return explicit if explicit.isdigit() else ""
    token = bot_token()
    if ":" in token:
        prefix = token.split(":", 1)[0]
        return prefix if prefix.isdigit() else ""
    return ""


def polling_enabled() -> bool:
    """Автозапуск бота при старте сервиса: по умолчанию включён."""
    flag = (os.environ.get("TELEGRAM_BOT_POLLING") or "1").strip().lower()
    return bool(bot_token()) and flag not in ("0", "false", "no", "off")


# ---------------------------------------------------------------- Bot API
def _call(method: str, payload: dict | None = None, timeout: int = 20) -> dict:
    """Вызов метода Bot API. Возвращает result, при ошибке — TelegramBotError.

    Токен подставляется в URL, но в текст исключения НЕ попадает: сообщения
    об ошибках уходят в логи Render, и токен там светить нельзя.
    """
    token = bot_token()
    if not token:
        raise TelegramBotError("TELEGRAM_BOT_TOKEN не задан")
    url = API_ROOT.format(token=token, method=method)
    data = json.dumps(payload or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:  # 4xx/5xx от Bot API
        try:
            body = json.loads(e.read().decode("utf-8"))
            desc = body.get("description") or ""
        except Exception:
            desc = ""
        raise TelegramBotError(f"{method}: HTTP {e.code} {desc}".strip())
    except Exception as e:  # сеть, таймаут, битый JSON
        raise TelegramBotError(f"{method}: {type(e).__name__}")
    if not body.get("ok"):
        raise TelegramBotError(f"{method}: {body.get('description') or 'ok=false'}")
    return body.get("result")


def send_message(chat_id: int | str, text: str, keyboard: dict | None = None) -> dict:
    """Отправка текста (HTML-разметка разрешена, ссылки — <a href>)."""
    payload: dict = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if keyboard:
        payload["reply_markup"] = keyboard
    return _call("sendMessage", payload)


def notify_support(text: str) -> bool:
    """Пересылает текст владельцу бота. True — если Telegram принял сообщение."""
    chat = support_chat_id()
    if not chat:
        log.warning("support: SUPPORT_CHAT_ID не задан, сообщение только в БД")
        return False
    try:
        send_message(chat, text)
        return True
    except TelegramBotError as e:
        log.warning("support: не удалось отправить: %s", e)
        return False


# ---------------------------------------------------------------- тексты
def _lang(update: dict) -> str:
    """Язык ответа: русский по умолчанию, английский для en-локалью."""
    msg = update.get("message") or {}
    code = ((msg.get("from") or {}).get("language_code") or "").lower()
    return "en" if code.startswith("en") else "ru"


def _site_keyboard(lang: str) -> dict:
    label = "Open Admitly" if lang == "en" else "Открыть Admitly"
    return {"inline_keyboard": [[{"text": label, "url": site_url()}]]}


def _first_name(update: dict) -> str:
    """Имя для приветствия — только если это настоящее имя.

    В Telegram у части аккаунтов вместо имени стоит заглушка («-», «.», эмодзи,
    пустая строка). Раньше она попадала в текст, и бот здоровался «Привет, -!».
    Поэтому имя принимаем, только если в нём есть хотя бы одна буква.
    """
    msg = update.get("message") or {}
    raw = ((msg.get("from") or {}).get("first_name") or "").strip()
    return raw if any(ch.isalnum() for ch in raw) else ""


def start_text(update: dict) -> str:
    lang = _lang(update)
    name = _first_name(update)
    if lang == "en":
        hello = f"Hi, {name}!" if name else "Hi!"
        return (
            f"{hello}\n\n"
            "I'm the <b>Admitly</b> bot. I help you pick universities without guessing: "
            "you swipe through cards, and I score each one — <b>Match Score</b> (how well it "
            "fits you) and <b>Admission Reality</b> (whether your grades make it realistic).\n\n"
            "Everything else lives on the website: a profile in a couple of minutes, saved "
            "universities, applications and deadlines in one place.\n\n"
            "Tap the button below to open it — signing in with Telegram works right there.\n\n"
            "/help — if you forget what I can do"
        )
    hello = f"Привет, {name}!" if name else "Привет!"
    return (
        f"{hello}\n\n"
        "Я бот <b>Admitly</b>. Помогаю выбирать вуз не на глаз: свайпаешь карточки, "
        "а я считаю <b>Match Score</b> — насколько вуз тебе подходит, и "
        "<b>Admission Reality</b> — реально ли поступить с твоими баллами.\n\n"
        "Всё остальное на сайте: профиль за пару минут, сохранённые вузы, "
        "заявки и дедлайны в одном месте.\n\n"
        "Жми кнопку ниже — вход через Telegram уже внутри.\n\n"
        "/help — если забудешь, что я умею"
    )


def help_text(update: dict) -> str:
    lang = _lang(update)
    site = site_url()
    if lang == "en":
        return (
            "<b>What I can do</b>\n"
            "/start — introduce Admitly and why it's useful\n"
            "/site — send the website link\n"
            "/help — this message\n\n"
            f"Swiping, Match Score and applications live on the site: {site}\n"
            "Signing in with Telegram is available there."
        )
    return (
        "<b>Что я умею</b>\n"
        "/start — расскажу про Admitly и зачем он тебе\n"
        "/site — пришлю ссылку на сайт\n"
        "/help — это сообщение\n\n"
        f"Свайпы, Match Score и заявки — на сайте: {site}\n"
        "Вход через Telegram там же, аккаунт создаётся сам при первом входе."
    )


def site_text(update: dict) -> str:
    lang = _lang(update)
    site = site_url()
    if lang == "en":
        return (
            f"Here's Admitly: {site}\n"
            "Sign in with Telegram right on the site — your account is created on first login."
        )
    return (
        f"Вот Admitly: {site}\n"
        "Заходи и входи через Telegram — аккаунт создастся сам при первом входе."
    )


def support_ack_text(update: dict) -> str:
    if _lang(update) == "en":
        return "Got it — passed your message to support. They'll get back to you here or at the contact you left."
    return "Принял — передал сообщение в поддержку. Ответим здесь или по контакту, который ты оставил."


def unknown_text(update: dict) -> str:
    lang = _lang(update)
    if lang == "en":
        return (
            "I don't know that one.\n"
            "I keep it simple: /start — about Admitly, /help — help, /site — website link.\n"
            "Start with /start."
        )
    return (
        "Такой команды у меня нет.\n"
        "Я умею немного: /start — про Admitly, /help — помощь, /site — ссылка на сайт.\n"
        "Лучше начни с /start."
    )


# ---------------------------------------------------------------- обработка
def handle_update(update: dict, sender: Callable[..., dict] | None = None) -> dict | None:
    """Обрабатывает один update и отправляет ответ.

    sender — функция отправки (по умолчанию настоящий send_message);
    подменяется в тестах, чтобы проверять текст ответов без сети.
    Возвращает отправленный текст-ответ (для тестов), либо None.
    """
    send = sender or send_message
    msg = update.get("message")
    if not msg:
        return None  # редактирования, колбэки и прочее бот не обрабатывает
    chat_id = (msg.get("chat") or {}).get("id")
    if chat_id is None:
        return None

    text = (msg.get("text") or "").strip()
    # Команда — первое слово без «@botname» (в группах Telegram дописывает его).
    command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""

    if command == "/start":
        body = start_text(update)
        send(chat_id, body, _site_keyboard(_lang(update)))
        return body
    if command == "/help":
        body = help_text(update)
        send(chat_id, body, _site_keyboard(_lang(update)))
        return body
    if command == "/site":
        body = site_text(update)
        send(chat_id, body, _site_keyboard(_lang(update)))
        return body
    if command == "/id":
        # Техническая команда: нужна, чтобы один раз настроить поддержку —
        # владелец присылает свой id, и он попадает в SUPPORT_CHAT_ID.
        body = f"Твой Telegram ID: {chat_id}"
        send(chat_id, body)
        return body
    # Обычный текст без команды — это обращение в поддержку. Пересылаем
    # владельцу бота (SUPPORT_CHAT_ID) и подтверждаем отправителю.
    support = support_chat_id()
    if text and not command and support and str(chat_id) != support:
        user = msg.get("from") or {}
        uname = "@" + user["username"] if user.get("username") else ""
        who = " ".join(x for x in [user.get("first_name") or "", uname] if x).strip()
        header = f"💬 Поддержка Admitly\nОт: {who or 'без имени'} (id {chat_id})\n\n"
        notify_support(header + text)
        body = support_ack_text(update)
        send(chat_id, body)
        return body
    # Неизвестная команда или обычный текст — вежливая подсказка.
    body = unknown_text(update)
    send(chat_id, body)
    return body


# ---------------------------------------------------------------- polling
def _get_updates(offset: int | None, timeout: int = 25) -> list:
    payload: dict = {"timeout": timeout, "allowed_updates": ["message"]}
    if offset is not None:
        payload["offset"] = offset
    # urlopen-таймаут больше, чем long-poll таймаут Bot API: запрос держится
    # открытым до появления сообщения, это нормально.
    result = _call("getUpdates", payload, timeout=timeout + 15)
    return result if isinstance(result, list) else []


def _poll_forever() -> None:
    """Цикл long polling. Живёт в фоновом потоке до остановки приложения."""
    offset: int | None = None
    delay = _RETRY_MIN
    log.info("telegram bot: polling started")
    while not _stop_event.is_set():
        try:
            updates = _get_updates(offset)
            delay = _RETRY_MIN  # успешный цикл — сбрасываем backoff
            for upd in updates:
                uid = upd.get("update_id")
                if isinstance(uid, int):
                    offset = uid + 1
                try:
                    handle_update(upd)
                except Exception as e:  # один битый update не должен ронять цикл
                    log.warning("telegram bot: update failed: %s", e)
        except TelegramBotError as e:
            # 409 — где-то включён webhook или второй экземпляр бота. В логах
            # это видно сразу, повторять агрессивно не нужно.
            log.warning("telegram bot: %s (retry in %ss)", e, delay)
            _stop_event.wait(delay)
            delay = min(delay * 2, _RETRY_MAX)
        except Exception as e:
            log.warning("telegram bot: unexpected error: %s (retry in %ss)", e, delay)
            _stop_event.wait(delay)
            delay = min(delay * 2, _RETRY_MAX)
    log.info("telegram bot: polling stopped")


def configure_profile() -> None:
    """Название, описание и меню команд бота — через официальный Bot API.

    setMyName/setMyDescription/setMyShortDescription/setMyCommands применяются
    программно, чтобы после создания бота в @BotFather ничего не пришлось
    дозаполнять руками. Ошибки не критичны (например, у бота может быть
    ограничение на смену имени) — сервис из-за них не падает.
    """
    site = site_url()
    jobs = [
        ("setMyName", {"name": "Admitly"}),
        ("setMyShortDescription", {
            "short_description": "Подбор университетов, которые реально тебе подходят: свайпы, Match Score и шансы на поступление.",
        }),
        ("setMyDescription", {
            "description": (
                "Admitly помогает выбрать университет: свайпай вузы, а мы считаем "
                "Match Score (насколько вуз тебе подходит) и Admission Reality "
                "(реально ли поступить с твоими баллами). Профиль, заявки и "
                f"дедлайны — в одном месте: {site}"
            ),
        }),
        ("setMyCommands", {
            "commands": [
                {"command": "start", "description": "Начать: что такое Admitly"},
                {"command": "help", "description": "Что умеет бот"},
                {"command": "site", "description": "Ссылка на сайт"},
            ]
        }),
    ]
    for method, payload in jobs:
        try:
            _call(method, payload)
        except TelegramBotError as e:
            log.info("telegram bot: %s skipped (%s)", method, e)


def start_polling() -> bool:
    """Запускает фоновый поток бота. False — если бот не настроен/выключен."""
    global _thread
    if not polling_enabled():
        log.info("telegram bot: disabled (no TELEGRAM_BOT_TOKEN or polling off)")
        return False
    if _thread and _thread.is_alive():
        return True
    _stop_event.clear()
    try:
        configure_profile()
    except Exception as e:  # настройка профиля не должна мешать запуску
        log.info("telegram bot: profile setup skipped (%s)", e)
    _thread = threading.Thread(target=_poll_forever, name="telegram-bot", daemon=True)
    _thread.start()
    return True


def stop_polling() -> None:
    """Останавливает поток (вызывается при остановке приложения)."""
    _stop_event.set()
    global _thread
    if _thread and _thread.is_alive():
        _thread.join(timeout=5)
    _thread = None


def health() -> dict:
    """Состояние бота для диагностики (без секретов)."""
    return {
        "configured": bool(bot_token()),
        "polling": bool(_thread and _thread.is_alive()),
        "bot_id": bot_id() or None,
        "site_url": site_url(),
    }
