# GateKey (Paid Access)

Готовая платформа для продажи платного доступа через Telegram-бота: каталог товаров, оплата YooKassa, проверка платежа, выдача доступа и история покупок.

> Проект можно публиковать на GitHub как портфолио/шаблон. Перед публикацией убедитесь, что .env и секреты не попали в репозиторий.

## Что умеет проект

- **Telegram-бот (aiogram 3)**
  - красивое главное меню и карточки товаров (с фото)
  - каталог, покупка, проверка статуса оплаты
  - «Мои покупки» и поддержка
  - админ-панель в боте (статистика, заказы, пользователи, товары)
- **Backend (FastAPI)**
  - REST API (/api/v1, /api/admin)
  - webhook YooKassa (/webhooks/yookassa) с проверкой платежа через API YooKassa
  - idempotent-обработка платежей/вебхуков
- **Инфраструктура**
  - PostgreSQL, Redis, Kafka (+ outbox)
  - Docker Compose для локального запуска

## Стек

- Python 3.13, aiogram 3, FastAPI
- SQLAlchemy + asyncpg, Alembic/SQL schema
- PostgreSQL / Redis / Kafka
- YooKassa API
- Docker Compose

## Быстрый запуск (Windows / PowerShell)

### 1. Подготовка
`powershell
Copy-Item .env.example .env
`
Заполните в .env минимум:
- TELEGRAM_BOT_TOKEN
- YOOKASSA_SHOP_ID
- YOOKASSA_SECRET_KEY
- TELEGRAM_ADMIN_IDS (ваш Telegram ID, опционально)

### 2. Инфраструктура
`powershell
docker compose -f deploy/docker-compose.yml up -d
`

### 3. Зависимости
`powershell
uv venv --python 3.13 --seed .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e .[dev]
`

### 4. БД + демо-каталог
`powershell
.\.venv\Scripts\python.exe -m alembic stamp head
.\.venv\Scripts\python.exe scripts/seed.py
`

### 5. Запуск
`powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
`
`powershell
.\.venv\Scripts\python.exe -m app.bot.main
`

Или в cmd: 
un-all.cmd.

## Проверка
- API health: http://127.0.0.1:8000/healthz
- Ready: http://127.0.0.1:8000/readyz
- Swagger: http://127.0.0.1:8000/docs
- Бот: /start

## Важно про YooKassa webhook
На localhost YooKassa не сможет вызвать webhook напрямую.  
Для локальной проверки используйте кнопку **«Проверить оплату»** в боте (проект сам сверит статус в YooKassa API).

Для полностью автоматического подтверждения нужен публичный HTTPS URL на /webhooks/yookassa.

## Что настроить перед продажей
- товары/цены/тексты в scripts/seed.py
- выдачу доступа (канал/файл/ключ) под ваш продукт
- поддержку (SUPPORT_USERNAME / SUPPORT_URL)
- публичный домен + webhook YooKassa
- резервное копирование БД и мониторинг
- юридические документы (оферта/политика)
