# Admitly v2

Версия, где бэкенд и фронтенд живут на одном адресе: FastAPI отдаёт и API,
и сам интерфейс из папки `frontend/`. Один веб-сервис на Render вместо пары
«статический сайт + API» — так настроено в `render.yaml`.

```
main.py, auth.py, ...   бэкенд (FastAPI) в корне репозитория
data/                   каталог вузов (JSON)
frontend/               интерфейс: index.html, app.js, styles.css, unidata.js, assets/
render.yaml             один веб-сервис: pip install + uvicorn main:app
```

Запуск локально:

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Интерфейс откроется на `http://127.0.0.1:8000`, он же обслуживает `/health`
и все ручки API. Адрес API на фронте относительный (тот же origin), поэтому
отдельная настройка доменов и CORS не нужна.

Ниже — описание продукта и архитектуры из основного репозитория Admitly;
пути в нём указаны для старой раскладки (`Admitly/backend`, `Admitly/frontend`),
в этом репозитории файлы лежат в корне и в `frontend/`.

---

# Admitly

Сервис подбора университетов через свайпы: Match Score (совпадение по вкусу),
Admission Reality (оценка шансов по баллам). 500 вузов в каталоге, RU/EN,
светлая/тёмная темы, вход и регистрация, Premium (PDF-отчёт, доступ для
родителя/консультанта, приоритет в подборе).

## Что нового в этой версии

- **Лендинг**: мокап телефона теперь как настоящий iPhone — титановая рамка,
  чёрный безель, Dynamic Island с камерой, кнопки громкости и питания,
  спокойный наклон без лишнего «эйч-ти-си-глоу».
- **Шаг «Расскажи о себе»**: выпадающие списки «Откуда ты» и «Родной язык»
  получили аккуратные кнопки — скруглённые, с шевроном, подсветкой при
  наведении и фокусе, шеврон переворачивается при открытии. У каждого
  вопроса подсказка: «От этого зависят стипендии…», «Язык, на котором ты
  учился…». Формат выбора не менялся — только внешний вид.
- **Свежесть каталога**: на экране подбора и на вкладке стоимости появился
  бейдж «Цены проверены: …» — дата берётся из даты последнего изменения
  каталога (поле `updated_at` в `backend/data/catalog_meta.json`).
  При изменении каталога обнови это поле и запусти `python3 tools/make_unidata.py`.
- **Язык обучения — новый критерий подбора (вес 9%)**: вуз, где учат на твоём
  родном языке, получает максимум; учёба на английском засчитывается, если
  английский родной или сдан IELTS 6.5+ / TOEFL 90+ / DET 110+; другой язык
  без подготовки — честный барьер (снижение). Веса сбалансированы: направление
  31, стоимость 25–40 (чем меньше бюджет, тем важнее), шансы 13, исследования
  9, предпочтения 13, язык 9.
- **Стипендии и происхождение — теперь по-настоящему учитываются**:
  - Если стипендия вуза заявлена «только для граждан страны вуза» или в
    описании помощи прямо сказано «limited for internationals», а ты из
    другой страны — вуз НЕ получает за неё баллов в подборе, а на вкладке
    «Стоимость и помощь» появляется честное предупреждение.
  - Убрана старая дыра: раньше вузы с заявленным «Meets 100% need» (High)
    продолжали получать полный балл за помощь даже при пометке «limited for
    internationals». Теперь уровень снижается до Low и в фронте, и в бэке.
  - Пример эффекта (профиль «нужна помощь»): University of Michigan — match
    40 для иностранца против 47 для гражданина США, MIT — 48 против 73.
- **Карта в мобильной версии**: подпись «Нажми на регион, чтобы выбрать его
  или снять выбор» больше не капсом и без разреженных букв — обычный
  читаемый текст.

## Что нового в этой версии

- **Единый скоринг фронт/бэк (R06)**: `match_score()` в `scoring.py` — зеркало
  формулы `computeMatch()` из `app.js` (те же веса и пороги), карточки
  «Match» и «Reality» совпадают до смешного.
- **Свежесть каталога**: бейдж переименован в «Каталог обновлён: …» — это дата
  изменения данных, а не ручной сверки. Ручная сверка — поле `verified_at`
  в `backend/data/catalog_meta.json`.
- **Язык обучения (R03)**: явный список `teach_langs` у 40 записей каталога
  (KAUST, NYU Abu Dhabi, Нидерланды, Гонконг, Сингапур, KAIST и др.)
  бьёт фолбэк по стране — и на фронте (`UNI_EXTRA`), и на бэке
  (`scoring.language_fit`).
- **Дедлайны честно оценочные (R07)**: «≈» в карточке трекера, «(оценка)» в
  профиле вуза, и пометка «дедлайн этого цикла прошёл», если оценка уже
  позади, а статус заявки ещё активен.
- **Трекер изолирован по пользователю (R08)**: ключ localStorage
  `unimatch_tracker_v2:<userId>` — один аккаунт не видит заявки другого.
- **Мульти-специальности на бэке (R15)**: `users.majors` (JSON), полный набор
  сохраняется и восстанавливается, `major` — первая выбранная (совместимость).
- **Миграции**: `migrations.py` — версионные шаги (users.majors,
  sessions.expires_at, stripe_events, teach_langs), номер схемы в
  `schema_version`.
- **Stripe-цикл без дыр (R02)**: дедупликация событий по `stripe_events`,
  поиск пользователя по `subscription_id`, 502 при сбое Stripe (рётри),
  «тихий» fallback на 30 дней удалён.
- **Соцвход (R01)**: валидная Bearer-сессия любого гостевого/соц-аккаунта
  открывает все ручки пользователя; соц-аккаунт с верифицированным email
  сразу становится `is_registered`.
- **Telegram (R01)**: `auth_date` старше 1 часа отвергается (freshness).
- **Сессии**: TTL 30 дней, ручка `DELETE /users/{id}/sessions` (выход со всех
  устройств), лимит 10 неудачных логинов / 15 мин на (IP, email) → 429.
- **API-слои чистые (R17)**: `app.js` разбит логически на модули-секции
  (API-слой, scoring, tracker, UI), мёртвые ссылки на MONETIZATION_SPEC.md,
  README_backend.md и tools/build_data.py убраны.
- **render.yaml (R09)**: `rootDir: Admitly/backend` — путь теперь соответствует
  структуре репозитория.
- **CI**: `.github/workflows/ci.yml` гоняет все 5 наборов тестов на каждый
  push/PR.
- Проверено: test_scoring.py 30/30, test_auth.py 54 ok, test_catalog.py 24 ok,
  test_fixes.py 13/13, test_social.py (юнит) 7 ok.

## Структура

```
admitly/
├── render.yaml              # деплой API на Render (rootDir: Admitly/backend)
├── .github/workflows/ci.yml # CI: 5 наборов тестов на каждый push/PR
├── README.md                # этот файл
├── tools/
│   └── make_unidata.py      # генератор frontend/unidata.js из каталога
├── backend/                 # FastAPI API (Python)
│   ├── main.py              # точка входа (uvicorn main:app)
│   ├── models.py            # таблицы БД (users, swipes, sessions, share_links, stripe_events)
│   ├── schemas.py           # Pydantic-схемы запросов/ответов
│   ├── scoring.py           # Match Score, шансы, язык, стипендии
│   ├── auth.py              # регистрация/вход, pbkdf2-хэши, Bearer-сессии
│   ├── social_auth.py       # Google/Яндекс/Telegram — проверка токенов
│   ├── payments.py          # Stripe-чекаут и вебхуки
│   ├── entitlements.py      # Premium-права
│   ├── migrations.py        # версионные миграции схемы (schema_version)
│   ├── placements.py        # партнёрские переходы (/go)
│   ├── database.py          # подключение БД (SQLite по умолчанию / Postgres)
│   ├── seed_data.py         # заливка каталога вузов в БД при старте
│   ├── data/universities.json   # 500 вузов — источник истины каталога
│   ├── data/catalog_meta.json   # verified_at — дата ручной сверки цен
│   ├── test_*.py            # тесты (см. «Тесты»)
│   ├── requirements.txt     # зависимости
│   ├── runtime.txt          # версия Python для Render
│   └── file.env.example     # пример переменных окружения
└── frontend/                # статический сайт (без сборки)
    ├── index.html
    ├── app.js               # всё приложение (vanilla JS)
    ├── styles.css
    ├── unidata.js           # справочник вузов (генерируется tools/make_unidata.py)
    └── assets/              # логотипы, иконки
```

## Как запустить (локально)

Нужен Python 3.12+.

### 1. Бэкенд

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

При первом старте база создаётся автоматически (SQLite-файл `unimatch.db`
рядом с кодом), и каталог 402 вузов заливается из `data/universities.json`.

Проверка: открой http://127.0.0.1:8000/health — должно быть
`{"status":"ok","universities":402}`.

Хочешь потестировать Premium-функции без оплаты:

```bash
ADMITLY_DEMO_PREMIUM=1 uvicorn main:app --host 127.0.0.1 --port 8000
```

### 2. Фронтенд

Фронтенд — статика, но открывать index.html двойным кликом (file://) нельзя:
приложение ходит в API. Подними любой статический сервер:

```bash
cd frontend
python3 -m http.server 5500
```

Открой в браузере:

```
http://localhost:5500/?api=http://127.0.0.1:8000
```

Параметр `?api=` переключает приложение на локальный бэкенд (без него —
боевой адрес на Render). Дальше: «Начать бесплатно» → 5 шагов онбординга →
подборка.

### 3. Тесты

Важно: тесты используют самописный фреймворк `check()` (плюс `unittest` в
`test_fixes.py`), запускать их нужно напрямую — `python3 -m unittest` их не
найдёт (0 тестов):

```bash
cd backend
python3 test_scoring.py    # юнит-тесты скоринга — сервер не нужен
python3 test_social.py     # соцвход/оплата: юнит-часть без сервера
python3 test_fixes.py      # миграции, teach_langs, Stripe-дедуп — без сервера
python3 test_auth.py       # интеграционные — нужен поднятый uvicorn (порт 8000)
python3 test_catalog.py    # интеграционные — тоже
```

CI (`.github/workflows/ci.yml`) гоняет все пять наборов на каждый push/PR.

Актуальный статус: scoring 30/30, auth 54 ok, catalog 24 ok, fixes 13/13,
social (юнит) 7 ok.

## Соцвход (Google / Яндекс / Telegram)

Связка «аккаунт провайдера → профиль Admitly» хранится в БД (таблица
`social_accounts`), токены провайдеров проверяет **бэкенд** (`social_auth.py`):
Google — проверка подписи ID token и Client ID через google-auth, Яндекс — login.yandex.ru/info,
Telegram — HMAC-подпись Login Widget токеном бота (плюс freshness: `auth_date`
старше 1 часа отвергается). Фронт только получает токен и присылает его на
`POST /auth/social` — как и email-вход, соцвход выдаёт серверную сессию и
«усыновляет» текущую гостевую (прогресс не теряется).

Валидная Bearer-сессия открывает все ручки пользователя (гостя и
зарегистрированного): `/users/{id}`, свайпы, трекер. Соц-аккаунт с
верифицированным email сразу помечается `is_registered` — можно задать пароль
и входить по email.

Чтобы кнопки заработали, нужны ключи:

| Провайдер | Что получить | Куда вставить |
|---|---|---|
| Google | OAuth client ID (Web) | `OAUTH.google` в `frontend/app.js` и `GOOGLE_CLIENT_ID` в `social_auth.py`. В Authorized JavaScript origins нужен `https://admitly-v2.onrender.com` |
| Яндекс | ClientID приложения | `OAUTH.yandex` в `frontend/app.js` |
| Telegram | токен бота от @BotFather + `/setdomain` | `OAUTH.telegram` = числовая часть до `:`; полный токен — в env `TELEGRAM_BOT_TOKEN` |

Без ключей кнопки честно показывают «скоро» — никаких мёртвых кнопок.
Подделанный токен сервер отвергает с 401 (проверено тестами).

## Оплата Premium (Stripe)

Полный цикл без фейков: `POST /payments/checkout-session` отдаёт URL
платёжной страницы Stripe → фронт делает `location.href` → после оплаты
Stripe присылает вебхук `POST /payments/webhook` (подпись проверяется
секретом) → бэкенд включает `Entitlement.plan=premium` до конца оплаченного
периода. Отмена подписки или неоплата — план возвращается в `free`.

Дедупликация вебхуков по `stripe_events` (id события), повторная доставка
`invoice.paid` находит пользователя по `subscription_id`, сбой обращения к
Stripe отдаёт 502 — Stripe повторит доставку. Ничего не теряется и не
двойится.

**Поведение без ключей честное:** `GET /payments/config` говорит
`{stripe: false}`, чекаут отвечает 503, кнопки оплаты не рисуются.

Что нужно задать в env (см. `backend/file.env.example`):

```
STRIPE_SECRET_KEY=sk_test_...        # Developers -> API keys
STRIPE_PRICE_ID=price_...            # продукт «Admitly Premium»
STRIPE_WEBHOOK_SECRET=whsec_...      # Developers -> Webhooks
FRONTEND_URL=https://домен-фронта    # страницы успеха/отмены оплаты
```

Вебхук: `https://<api-домен>/payments/webhook`, события
`checkout.session.completed`, `customer.subscription.deleted`,
`invoice.payment_failed`. Тестовые карты Stripe: `4242 4242 4242 4242`
(успех), `4000 0000 0000 0002` (отказ).

## Перегенерация справочника вузов

Если правишь `backend/data/universities.json` (цены, стипендии, описания):

```bash
python3 tools/make_unidata.py
```

Скрипт перезапишет `frontend/unidata.js` — его читает фронтенд для карточек,
описаний и фото.

## Деплой

- **API**: Render, сервис из `render.yaml` (rootDir `Admitly/backend`). Обязательно
  задай `DATABASE_URL` (Postgres) — без него данные будут жить в SQLite и
  пропадут при перезапуске. В `ADMITLY_CORS_ORIGINS` укажи домен фронтенда.
- **Фронтенд**: любую статику (Render Static Site, Netlify, Vercel, GitHub
  Pages). В `app.js` найди `const prod = 'https://admitly-api-isod.onrender.com'`
  и подставь адрес своего API.

## Сессии и безопасность

- Bearer-сессии с TTL 30 дней (`sessions.expires_at`), `DELETE
  /users/{id}/sessions` — выход со всех устройств.
- Лимит на подбор пароля: 10 неудачных попыток за 15 минут на пару
  (IP, email) → 429 (в памяти процесса).
- Share-ссылки (`share_links`) — только чтение (GET), Premium-контент
  (PDF-отчёт) по ссылке не отдаётся: серверная проверка прав в
  `entitlements.py` (402 Paywall), а не «доверие фронтенда».

## Что дальше (идеи продолжения)

1. **Запустить прод** — GitHub → Render (Postgres + API + Static Site),
   env-переменные из `backend/file.env.example`. Код оплаты и соцвхода уже
   готов — оживают при вставке ключей.
2. **Восстановление пароля** — роуты «забыл пароль» + email-сервис
   (Resend, 100 писем/день бесплатно).
3. **Дедлайны и заявки** — таблица реальных дедлайнов вуза (сейчас оценка)
   + напоминания в шортлист.

## Вход через Telegram и бот Admitly

Серверная часть входа через Telegram (проверка HMAC-подписи Login Widget, защита
от повторного использования входа, привязка Telegram ID к аккаунту в таблице
`social_accounts`) и Telegram-бот Admitly (`telegram_bot.py`: `/start`, `/help`,
`/site`, описание бота и меню команд) описаны в [TELEGRAM_SETUP.md](TELEGRAM_SETUP.md):
переменные окружения, настройки в @BotFather (`/newbot`, `/setdomain`) и шаги на
Render. Без переменной `TELEGRAM_BOT_TOKEN` бот не запускается, а сайт работает
как раньше.
