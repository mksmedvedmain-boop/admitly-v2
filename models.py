from datetime import datetime

from sqlalchemy import Column, Integer, String, Float, Boolean, ForeignKey, JSON, DateTime, UniqueConstraint
from sqlalchemy.orm import relationship
from copy import deepcopy
from database import Base

# Дефолты ниже намеренно совпадают с дефолтным state.profile из app.js,
# чтобы «пустой» пользователь на бэкенде выглядел точно так же, как гость на фронте
# до прохождения онбординга.
DEFAULT_TESTS = {
    "SAT": {"taken": True, "score": 1350},
    "ACT": {"taken": False, "score": 30},
    "IELTS": {"taken": False, "score": 7},
}


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)

    # Гостевая сессия: guestId генерируется на фронтенде и хранится в localStorage
    # (см. generateGuestId() / GUEST_KEY в unimatch-demo.html). Когда фронт подключится
    # к этому бэкенду, тот же guest_token начнёт использоваться как ключ синхронизации
    # вместо localStorage — сам объект user.profile при этом не меняется.
    guest_token = Column(String, unique=True, index=True, nullable=True)
    is_guest = Column(Boolean, default=True)  # == !isRegistered на фронте
    email = Column(String, unique=True, nullable=True)
    # Ник в приложении: выбирает сам пользователь при регистрации. Хранится в
    # том виде, в каком введён, а уникальность проверяется без учёта регистра
    # (см. _nickname_taken в main.py). У старых аккаунтов может быть пусто —
    # тогда интерфейс показывает направление/email.
    nickname = Column(String, index=True, nullable=True)
    # email_confirmed: почта доказана кодом из письма. У аккаунтов, созданных
    # до появления подтверждения, и у соцвхода (провайдер сам ручается за
    # адрес) считается подтверждённой.
    email_confirmed = Column(Boolean, default=False)
    # Пароль для /auth/login. None у чистых гостей; выставляется только через
    # POST /auth/register. «Мягкая» email-регистрация (POST /users/{id}/register)
    # пароль не трогает — такой аккаунт сможет задать пароль позже через
    # /auth/register с тем же email.
    password_hash = Column(String, nullable=True)
    lang = Column(String, default="ru")  # "ru" | "en" — фронт двуязычный (STRINGS.ru / STRINGS.en)
    # Страна/родной язык студента (профиль шага "About you"): влияют на
    # domestic/international логику финансовой помощи и подсказки тестов.
    home_country = Column(String, default="")
    native_lang = Column(String, default="")

    # Академический профиль (onboarding, шаг "Academic profile")
    gpa = Column(Float, default=3.6)
    # Три независимых теста, а не один test_type/test_score — фронт позволяет отметить
    # SAT, ACT и IELTS независимо (profile.tests.{SAT,ACT,IELTS}.{taken,score}).
    tests = Column(JSON, default=lambda: deepcopy(DEFAULT_TESTS))
    major = Column(String, default="Computer Science")  # свободная строка; список категорий — MAJOR_CATEGORIES на фронте
    # Мультивыбор специальностей с онбординга (profile.majors на фронте).
    # major остаётся первой выбранной — обратная совместимость старых клиентов.
    majors = Column(JSON, default=list)
    degree_level = Column(String, default="bachelor")  # "bachelor" | "master" | "phd"

    # Предпочтения (onboarding, шаг "Preferences")
    size = Column(String, nullable=True)      # "Small" | "Medium" | "Large"
    setting = Column(String, nullable=True)   # "Urban" | "Suburban" | "Coastal"
    climate = Column(String, nullable=True)   # "Warm" | "Moderate" | "Cold"
    research = Column(Integer, default=3)     # 1-5
    budget = Column(Integer, default=40000)   # $/год
    needs_aid = Column(Boolean, nullable=True)  # None = не указано в онбординге

    # Регионы (onboarding, шаг "Where to study") — JSON-списки, как на фронте
    continents = Column(JSON, default=list)  # e.g. ["na", "eu"]
    countries = Column(JSON, default=list)   # e.g. ["USA", "Canada"]

    swipes = relationship("Swipe", back_populates="user")
    entitlement = relationship("Entitlement", uselist=False, back_populates="user", cascade="all, delete-orphan")


class University(Base):
    __tablename__ = "universities"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    city = Column(String)
    country = Column(String, index=True)
    continent = Column(String, index=True)  # "na" | "sa" | "eu" | "af" | "as" | "oc"

    cost = Column(Integer)             # $/год
    acceptance = Column(Float)         # 0.0 - 1.0 — общий acceptance rate

    # Средние 50% (25-й / 75-й перцентиль) поступивших — так Admission Reality на
    # фронте (admissionReality()) сравнивает профиль абитуриента с реальным Common
    # Data Set диапазоном, а не только с общим acceptance rate.
    gpa25 = Column(Float)
    gpa75 = Column(Float)
    sat25 = Column(Integer)
    sat75 = Column(Integer)

    size = Column(String)              # "Small" | "Medium" | "Large"
    setting = Column(String)           # "Urban" | "Suburban" | "Coastal"
    climate = Column(String)           # "Warm" | "Moderate" | "Cold"
    research = Column(Integer)         # 1-5
    cs = Column(Integer)               # 0-100, сила CS-программы (сознательно единственная
                                        # оцениваемая специальность в MVP — см. README)

    # Данные каталога, нужные серверному скорингу (совпадают с unidata.js на
    # фронте): стоимость обучения/проживания отдельно, тип помощи и сила
    # программ по 8 направлениям (порядок DIRS: cs, eng, math, biz, social,
    # health, humanities, law). Раньше были только во фронтовом UNI_DATA, и
    # серверный Match Score расходился с экраном пользователя.
    tuition = Column(Integer)          # $/год за обучение
    living = Column(Integer)           # $/год проживание
    aid_type = Column(String)          # "full" | "gov" | "need" | "merit" | "low" | ""
    strengths = Column(JSON, default=list)  # 8 чисел 0-100 по направлениям
    # Языки, на которых реально ведётся обучение (["en"], ["de","en"], ...).
    # None/[] -> фолбэк на язык страны (COUNTRY_TEACH_LANG в scoring.py).
    teach_langs = Column(JSON, nullable=True)

    tags = Column(JSON, default=list)

    # Финансовая помощь — как вложенный aid{level,merit,note} на фронте
    aid_level = Column(String, default="Medium")   # "High" | "Medium" | "Low"
    aid_merit = Column(Boolean, default=False)
    aid_note = Column(String, default="")

    # Фото сознательно не хранится в БД (см. README, раздел "Фото вузов") —
    # это забота фронта/CDN, а не бэкенда.


class AuthSession(Base):
    """Серверная сессия зарегистрированного пользователя: непрозрачный токен
    (secrets.token_urlsafe), а не JWT. Выдаётся /auth/register и /auth/login
    (и /auth/social — см. ниже), удаляется /auth/logout. Персональные ручки
    зарегистрированных пользователей требуют этот токен — знание числового id
    или guestId чужого аккаунта больше не даёт доступ к его данным.

    expires_at: сессия живёт 30 дней с момента выдачи (см. _require_access) —
    утечка токена перестаёт быть вечной проблемой. Все сессии пользователя
    отзываются DELETE /users/{id}/sessions (например, при подозрении на
    компрометацию)."""
    __tablename__ = "auth_sessions"

    token = Column(String, primary_key=True)
    user_id = Column(Integer, index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=True)  # None у записей до миграции


class Swipe(Base):
    """Свайп = ТЕКУЩЕЕ решение пользователя по вузу, а не событие истории.
    Пара (user_id, university_id) уникальна: повторный свайп по тому же вузу
    обновляет liked (upsert в record_swipe), поэтому like → dislike честно
    убирает вуз из Matches, а история не раздувается дублями."""
    __tablename__ = "swipes"
    __table_args__ = (UniqueConstraint("user_id", "university_id"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    university_id = Column(Integer, ForeignKey("universities.id"))
    liked = Column(Boolean)  # True = like (свайп вправо), False = dislike (свайп влево)

    user = relationship("User", back_populates="swipes")
    university = relationship("University")


class Entitlement(Base):
    """Платный доступ пользователя. plan: "free" | "premium". active_until=None —
    бессрочно (демо-ручка). План выставляется вебхуком Stripe (payments.py):
    checkout.session.completed включает premium, invoice.paid продлевает,
    customer.subscription.deleted / invoice.payment_failed отключают.
    stripe_customer_id / stripe_subscription_id связывают пользователя с
    подпиской Stripe, чтобы события продления находили своего владельца."""
    __tablename__ = "entitlements"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    plan = Column(String, default="free", nullable=False)
    active_until = Column(DateTime, nullable=True)
    stripe_customer_id = Column(String, nullable=True)
    stripe_subscription_id = Column(String, nullable=True)

    user = relationship("User", back_populates="entitlement")


class StripeEvent(Base):
    """Обработанные события вебхука Stripe (event.id) — защита от повторов:
    Stripe ретраит вебхуки, повторная обработка checkout/invoice не должна
    сдвигать дату окончания подписки."""
    __tablename__ = "stripe_events"

    event_id = Column(String, primary_key=True)
    event_type = Column(String)
    processed_at = Column(DateTime, default=datetime.utcnow)


class ShareLink(Base):
    """Ссылка «только для чтения» для родителя/консультанта (Premium-фича
    «Доступ для родителя»). Токен выдаёт владелец аккаунта; по GET /share/{token}
    публично виден его список Matches с шансами — без входа в аккаунт. Владелец
    может отозвать ссылку (DELETE /users/{id}/share) — строка удаляется, и токен
    перестаёт работать."""
    __tablename__ = "share_links"

    token = Column(String, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class SocialAccount(Base):
    """Привязка соцвхода (Google/Яндекс/Telegram) к пользователю Admitly.

    Токены провайдеров проверяются на СЕРВЕРЕ (social_auth.py) — связка
    «аккаунт провайдера → user.id» хранится здесь, в БД, а не в localStorage
    браузера. Один пользователь может иметь несколько привязок разных
    провайдеров; вход по любой из них выдаёт серверную сессию (как /auth/login)."""
    __tablename__ = "social_accounts"

    provider = Column(String, primary_key=True)          # "google" | "yandex" | "telegram"
    provider_user_id = Column(String, primary_key=True)  # стабильный id у провайдера (sub / id / user_id)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    email = Column(String, nullable=True)                # если провайдер дал email
    created_at = Column(DateTime, default=datetime.utcnow)

    user = relationship("User")


class TelegramLoginUse(Base):
    """Одноразовость payload'а Telegram Login Widget (защита от replay).

    Подпись виджета (HMAC-SHA256) доказывает, что данные выдал Telegram, но
    сама по себе не мешает отправить один и тот же валидный payload повторно:
    пока auth_date моложе 24 часов (см. social_auth.TELEGRAM_AUTH_MAX_AGE),
    он принимался бы снова и снова — например, перехваченный в логах или
    истории браузера.

    Здесь хранится отпечаток уже использованного входа: sha256 от
    «telegram_id:auth_date:hash». Повторный вход с тем же отпечатком
    отклоняется (401), а настоящий новый вход Telegram всегда выдаёт новый
    auth_date и новую подпись — ему отпечаток не мешает.
    """
    __tablename__ = "telegram_login_uses"

    fingerprint = Column(String, primary_key=True)      # sha256(id:auth_date:hash)
    telegram_id = Column(String, index=True, nullable=False)
    auth_date = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class EmailCode(Base):
    """Одноразовый код подтверждения email (регистрация, смена почты).

    Хранится НЕ сам код, а его sha256: утечка БД не даёт возможности
    подтвердить чужой адрес. Одна активная запись на (email, purpose):
    повторная отправка перезаписывает код, а не плодит пачку живых кодов.

    payload — черновик регистрации (уже захэшированный пароль, ник, язык,
    guestId), чтобы между «отправили код» и «ввели код» не держать пароль
    в открытом виде ни в БД, ни в памяти процесса.
    """
    __tablename__ = "email_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, index=True, nullable=False)
    purpose = Column(String, default="register", nullable=False)  # "register" | "reset"
    code_hash = Column(String, nullable=False)                    # sha256(email:code)
    payload = Column(JSON, default=dict)
    attempts = Column(Integer, default=0)                         # неверные попытки ввода
    sent_count = Column(Integer, default=1)                       # сколько раз отправляли
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False)

    __table_args__ = (UniqueConstraint("email", "purpose", name="uq_email_codes_email_purpose"),)


class SupportMessage(Base):
    """Обращение в поддержку из приложения или из бота.

    Сообщение сохраняется в БД (чтобы ничего не потерялось, даже если Telegram
    недоступен) и сразу пересылается владельцу бота в Telegram — см.
    telegram_bot.notify_support() и переменную окружения SUPPORT_CHAT_ID.
    """
    __tablename__ = "support_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    telegram_id = Column(String, nullable=True)          # если писали из бота
    name = Column(String, nullable=True)
    contact = Column(String, nullable=True)              # email/@username/телефон
    message = Column(String, nullable=False)
    page = Column(String, nullable=True)                 # откуда пришло: экран/URL
    delivered = Column(Boolean, default=False)           # ушло ли в Telegram
