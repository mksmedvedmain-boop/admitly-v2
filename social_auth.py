"""
Серверная проверка токенов соцвхода (Google / Яндекс / Telegram).

Раньше связка «аккаунт провайдера → user.id» жила в localStorage браузера
(completeSocialLogin в app.js) — её можно подделать, и это не вход, а
косметика. Теперь фронт присылает токен провайдера, а ЭТОТ модуль проверяет
его у провайдера, и связка хранится в таблице social_accounts БД.

Проверки:
  Google   — проверяем подпись ID-токена, срок, издателя и аудиторию.
  Яндекс   — access_token дергает login.yandex.ru/info (официальный способ
             из документации Яндекс ID).
  Telegram — Login Widget присылает data с полем hash: HMAC-SHA256 от
             data_check_string с секретом = sha256(токен бота). Проверяем
             сами (токен бота в env TELEGRAM_BOT_TOKEN, на фронт не отдаётся)
             плюс свежесть auth_date (не старше 24 часов, не «из будущего»).

Зависимости — только stdlib (urllib), чтобы не тянуть SDK ради двух запросов.
"""
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request

TIMEOUT = 10  # секунд на запрос к провайдеру

# Свежесть Telegram Login Widget: auth_date не старше 24 часов, будущее —
# не дальше 5 минут (поправка на рассинхрон часов). Без этой проверки
# корректно подписанный payload 1970 года принимался бы бесконечно —
# это replay-вектор (R05 технического ревью от 14.11.2026).
TELEGRAM_AUTH_MAX_AGE = 24 * 60 * 60
TELEGRAM_CLOCK_SKEW = 5 * 60


class SocialVerifyError(Exception):
    """Токен не прошёл проверку. message — безопасен для показа пользователю."""


def _http_get_json(url: str, headers: dict = None) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Admitly/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------------------------------------------------------- Google
GOOGLE_CLIENT_ID = "235332129312-n9fm870m7gmaiu5js0akk92mvfanq3uf.apps.googleusercontent.com"


def verify_google(id_token: str) -> dict:
    """Принимаем только подписанный Google ID token для веб-клиента Admitly."""
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token

    if not id_token or len(id_token) > 8192 or id_token.count(".") != 2:
        raise SocialVerifyError("Некорректный ответ Google")
    try:
        info = verify_oauth2_token(id_token, Request(), audience=GOOGLE_CLIENT_ID)
    except Exception as exc:
        raise SocialVerifyError("Не удалось подтвердить вход через Google. Попробуй ещё раз.") from exc
    if not info.get("sub") or info.get("aud") != GOOGLE_CLIENT_ID:
        raise SocialVerifyError("Неверный идентификатор Google")
    # Google отдаёт email только вместе с email_verified=true, и это подтверждение
    # владения адресом не зависит от домена: аккаунт Google можно создать на
    # существующий email (не gmail). Раньше такие адреса отбрасывались, из-за
    # чего успешный вход оставался «гостевым» — без регистрации и профиля.
    email = info.get("email") if info.get("email_verified") is True else None
    return {"provider_user_id": str(info["sub"]), "email": email}


def verify_yandex(access_token: str) -> dict:
    """access_token (Яндекс ID) -> {provider_user_id, email}.

    Официальный способ: GET login.yandex.ru/info с заголовком
    Authorization: OAuth <token>. Отдаёт id пользователя и default_email."""
    if not access_token:
        raise SocialVerifyError("Пустой токен Яндекса")
    try:
        info = _http_get_json(
            "https://login.yandex.ru/info?format=json",
            headers={"Authorization": "OAuth " + access_token},
        )
    except Exception:
        raise SocialVerifyError("Не удалось проверить токен Яндекса — попробуй ещё раз")
    if info.get("client_id") != "ffb73dd5150246d5a9202bc9fb6b8feb":
        raise SocialVerifyError("Ответ Яндекса предназначен для другого приложения")
    if not info.get("id"):
        raise SocialVerifyError("Токен Яндекса недействителен")
    return {
        "provider_user_id": str(info["id"]),
        "email": info.get("default_email") or None,
    }


# ---------------------------------------------------------------- Telegram
def verify_telegram(data: dict, bot_token: str) -> dict:
    """Payload Telegram Login Widget -> {provider_user_id, email=None}.

    Виджет присылает поля (id, first_name, auth_date, hash, ...). Подлинность
    доказывается hash = HMAC-SHA256(data_check_string, sha256(bot_token)).
    Без токена бота проверка невозможна — SocialVerifyError."""
    if not bot_token:
        raise SocialVerifyError("Вход через Telegram не настроен на сервере")
    if not isinstance(data, dict) or not data.get("id") or not data.get("hash"):
        raise SocialVerifyError("Неполный ответ Telegram Login Widget")
    received_hash = str(data["hash"])
    # data_check_string: все поля КРОМЕ hash, отсортированные по алфавиту,
    # «ключ=значение», разделённые переносом строки — как в документации.
    dcs = "\n".join(
        f"{k}={v}" for k, v in sorted(data.items())
        if k != "hash" and isinstance(v, (str, int, float))
    )
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    expected = hmac.new(secret_key, dcs.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received_hash, expected):
        raise SocialVerifyError("Подпись Telegram не совпала — данные подделаны или повреждены")

    # Свежесть payload: подпись защищает от подделки, но НЕ от повтора —
    # старый валидный payload можно слать бесконечно. auth_date (unix-время
    # авторизации) не должен быть старше 24 часов и «из будущего» дальше
    # TELEGRAM_CLOCK_SKEW секунд.
    try:
        auth_date = int(data["auth_date"])
    except (KeyError, TypeError, ValueError):
        raise SocialVerifyError("В ответе Telegram нет времени авторизации (auth_date)")
    now = int(time.time())
    if now - auth_date > TELEGRAM_AUTH_MAX_AGE:
        raise SocialVerifyError("Данные входа Telegram устарели — войди заново")
    if auth_date - now > TELEGRAM_CLOCK_SKEW:
        raise SocialVerifyError("Время авторизации Telegram в будущем — проверь часы устройства")

    return {
        "provider_user_id": str(data["id"]),
        "email": None,  # Telegram email не даёт
    }


# ---------------------------------------------------------------- диспетчер
def verify(provider: str, payload) -> dict:
    """provider + payload запроса -> {provider_user_id, email}.

    Проверяет токен у соответствующего провайдера. Все ошибки —
    SocialVerifyError с сообщением, которое можно показать пользователю."""
    if provider == "google":
        return verify_google(payload.get("token") or "")
    if provider == "yandex":
        return verify_yandex(payload.get("token") or "")
    if provider == "telegram":
        return verify_telegram(payload.get("telegram_data") or {}, os.environ.get("TELEGRAM_BOT_TOKEN", ""))
    raise SocialVerifyError("Неизвестный провайдер входа")
