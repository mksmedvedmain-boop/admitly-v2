"""
Отправка писем (коды подтверждения email при регистрации).

Провайдер выбирается по переменным окружения — приложение работает без
единой правки кода, как только ключи появятся в Render:

  1) Resend (проще всего):  RESEND_API_KEY, опционально ADMITLY_MAIL_FROM
     Бесплатный тариф: 100 писем/день. Пока домен не подтверждён, Resend
     разрешает отправку только на адрес владельца аккаунта — для боевой
     рассылки любому пользователю нужно подтвердить домен.
     Пример: ADMITLY_MAIL_FROM="Admitly <noreply@yourdomain.com>"

  2) Обычный SMTP (Яндекс.Почта, Gmail, Mail.ru и т.п.):
     SMTP_HOST, SMTP_USER, SMTP_PASSWORD, опционально SMTP_PORT и SMTP_FROM.
     Для Яндекса: SMTP_HOST=smtp.yandex.ru, SMTP_PORT=465, пароль — «пароль
     приложения» из настроек Яндекс ID (обычный пароль не подойдёт).
     Для Gmail: SMTP_HOST=smtp.gmail.com, SMTP_PORT=465, пароль приложения.

Если не настроено ни то, ни другое — is_configured() == False, и регистрация
работает по старой схеме (без кода на почту), чтобы сайт не «сломался».
"""
import json
import os
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr

TIMEOUT = 15


class MailError(Exception):
    """Письмо не ушло. message безопасен для логов, но не для показа как есть."""


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def provider() -> str:
    """Какой провайдер настроен: 'resend' | 'smtp' | '' (не настроено)."""
    if _env("RESEND_API_KEY"):
        return "resend"
    if _env("SMTP_HOST") and _env("SMTP_USER") and _env("SMTP_PASSWORD"):
        return "smtp"
    return ""


def is_configured() -> bool:
    return bool(provider())


def _from_address() -> str:
    explicit = _env("ADMITLY_MAIL_FROM") or _env("SMTP_FROM")
    if explicit:
        return explicit
    if provider() == "resend":
        # Адрес по умолчанию у Resend: работает без своего домена.
        return "Admitly <onboarding@resend.dev>"
    return _env("SMTP_USER")


def _send_resend(to: str, subject: str, text: str, html: str) -> None:
    payload = json.dumps({
        "from": _from_address(),
        "to": [to],
        "subject": subject,
        "text": text,
        "html": html,
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {_env('RESEND_API_KEY')}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Resend стоит за Cloudflare: без явного User-Agent запрос с
            # дефолтным «Python-urllib/x.y» отбивается ошибкой 1010.
            "User-Agent": "Admitly/1.0 (+https://admitly-v2.onrender.com)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        raise MailError(f"resend http {e.code}: {detail}") from e
    except Exception as e:  # noqa: BLE001 — сеть/таймаут, наружу отдаём общий текст
        raise MailError(f"resend: {e}") from e


def _send_smtp(to: str, subject: str, text: str, html: str) -> None:
    host = _env("SMTP_HOST")
    port = int(_env("SMTP_PORT") or (465 if _env("SMTP_SSL") != "0" else 587))
    user = _env("SMTP_USER")
    password = _env("SMTP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("Admitly", _from_address()))
    msg["To"] = to
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=TIMEOUT,
                                  context=ssl.create_default_context()) as s:
                s.login(user, password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=TIMEOUT) as s:
                s.ehlo()
                s.starttls(context=ssl.create_default_context())
                s.ehlo()
                s.login(user, password)
                s.send_message(msg)
    except Exception as e:  # noqa: BLE001
        raise MailError(f"smtp: {e}") from e


def send(to: str, subject: str, text: str, html: str = "") -> None:
    """Отправить письмо. Бросает MailError, если провайдер не настроен/упал."""
    kind = provider()
    if not kind:
        raise MailError("mail provider is not configured")
    if kind == "resend":
        _send_resend(to, subject, text, html or f"<pre>{text}</pre>")
    else:
        _send_smtp(to, subject, text, html or f"<pre>{text}</pre>")


# ---------------------------------------------------------------- шаблон кода
CODE_TTL_MINUTES = 15


def verification_email(code: str, nickname: str = "", lang: str = "ru") -> tuple[str, str, str]:
    """(subject, text, html) письма с кодом подтверждения."""
    if lang == "en":
        subject = f"Your Admitly code: {code}"
        hello = f"Hi{', ' + nickname if nickname else ''}!"
        text = (
            f"{hello}\n\n"
            f"Your confirmation code is {code}.\n"
            f"Enter it in Admitly to finish creating your account. "
            f"The code is valid for {CODE_TTL_MINUTES} minutes.\n\n"
            "If you didn't sign up for Admitly, just ignore this email.\n\n"
            "— Admitly"
        )
        footer = "If you didn't sign up for Admitly, just ignore this email."
        cta = "Your confirmation code"
    else:
        subject = f"Код подтверждения Admitly: {code}"
        hello = f"Привет{', ' + nickname if nickname else ''}!"
        text = (
            f"{hello}\n\n"
            f"Твой код подтверждения — {code}.\n"
            f"Введи его в Admitly, чтобы завершить создание аккаунта. "
            f"Код действует {CODE_TTL_MINUTES} минут.\n\n"
            "Если ты не регистрировался в Admitly, просто проигнорируй это письмо.\n\n"
            "— Admitly"
        )
        footer = "Если ты не регистрировался в Admitly, просто проигнорируй это письмо."
        cta = "Твой код подтверждения"

    html = f"""<!doctype html>
<html lang="{lang}"><body style="margin:0;padding:0;background:#F4F5F9;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;">
  <div style="max-width:520px;margin:0 auto;padding:32px 20px;">
    <div style="background:#ffffff;border-radius:20px;padding:32px;border:1px solid #E6E8F0;">
      <div style="font-size:20px;font-weight:700;color:#2B2F4A;margin-bottom:20px;">Admitly</div>
      <p style="margin:0 0 12px;font-size:15px;color:#2B2F4A;">{hello}</p>
      <p style="margin:0 0 20px;font-size:15px;color:#5A6079;">{cta}:</p>
      <div style="font-size:34px;font-weight:700;letter-spacing:10px;color:#4B57C8;background:#EEF0FB;border-radius:14px;padding:18px 0;text-align:center;margin-bottom:22px;">{code}</div>
      <p style="margin:0;font-size:13px;line-height:1.6;color:#7A8098;">{footer}</p>
    </div>
    <p style="text-align:center;font-size:12px;color:#9AA0B4;margin:16px 0 0;">Admitly — find your fit</p>
  </div>
</body></html>"""
    return subject, text, html
