# GateKey — платформа платного доступа в Telegram

Проект представляет собой рабочий сервис продажи платного доступа через Telegram.
Я делал его как практический: собрать понятную связку «каталог → оплата → подтверждение → выдача доступа»,
которую можно запустить локально, показать в портфолио и доработать под реальный продукт.

Внутри две части: Telegram-бот для клиентов и FastAPI backend для API/вебхуков.
Плюс инфраструктура для данных и событий (PostgreSQL, Redis, Kafka) и готовая SQL-схема.

**Стек:** Python 3.13, aiogram 3, FastAPI, SQLAlchemy 2 (async) + asyncpg, PostgreSQL 16, Redis 7, Kafka (aiokafka), YooKassa API, Docker Compose, pytest, Ruff.

## Что умеет

**Клиент в Telegram**

- открывает главное меню и каталог товаров (карточки с фото, ценой и типом доступа);
- выбирает товар и создаёт заказ;
- оплачивает через YooKassa (ссылка на оплату);
- проверяет статус оплаты кнопкой в боте (подтягивает статус из YooKassa API);
- получает доступ после подтверждения оплаты;
- смотрит свои покупки и статус доступа в разделе «Мои покупки»;
- открывает разделы «Как это работает» и «Поддержка».

**Администратор в Telegram**

- открывает админ-панель в боте (по Telegram ID из `.env`);
- видит базовую статистику (пользователи, товары, заказы, выручка, активные доступы);
- смотрит последние заказы, список пользователей и список товаров.

**Backend / API**

- REST API для auth/каталога/заказов/доступов (`/api/v1/*`);
- админские API-эндпоинты (`/api/admin/*`);
- webhook YooKassa (`/webhooks/yookassa`) с проверкой платежа через API YooKassa;
- idempotent-обработка платежей и вебхуков (повторные события не ломают заказ);
- страницы сервиса: `/` и `/payment/result`;
- health-checks: `/healthz`, `/readyz`.

## Как устроена оплата

1. Бот создаёт заказ и платёж в YooKassa.
2. Пользователь оплачивает по ссылке.
3. Статус подтверждается:
   - автоматически через webhook `/webhooks/yookassa` (если есть публичный HTTPS),
   - или вручную кнопкой «Проверить оплату» (бот запрашивает статус в YooKassa API).
4. После успешной оплаты заказ подтверждается и доступ выдаётся (идемпотентно).

## Запуск (локально, Windows)

Нужны Python 3.13, `uv`, Docker Desktop.

### 1. Подготовка
```powershell
Copy-Item .env.example .env
```

Заполните в `.env` минимум:
- `TELEGRAM_BOT_TOKEN`
- `YOOKASSA_SHOP_ID`
- `YOOKASSA_SECRET_KEY`
- `TELEGRAM_ADMIN_IDS` (ваш Telegram ID, чтобы открыть админ-панель)

### 2. Инфраструктура
```powershell
docker compose -f deploy/docker-compose.yml up -d
```

### 3. Зависимости
```powershell
uv venv --python 3.13 --seed .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e .[dev]
```

### 4. База данных и демо-каталог
```powershell
.\.venv\Scripts\python.exe -m alembic stamp head
.\.venv\Scripts\python.exe scripts/seed.py
```

> `alembic stamp head` используется для текущей локальной схемы (SQL применён через `db/schema.sql`).
> Для чистого развёртывания с нуля используйте `alembic upgrade head`.

### 5. Запуск приложения

API:
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Бот (во втором терминале):
```powershell
.\.venv\Scripts\python.exe -m app.bot.main
```

Для удобства в `cmd` есть `run-bot.cmd` (только бот).

## Проверка

- Бот: отправьте `/start`
- API health: `http://127.0.0.1:8000/healthz`
- API ready: `http://127.0.0.1:8000/readyz`
- Swagger: `http://127.0.0.1:8000/docs`
- Страница после оплаты: `http://127.0.0.1:8000/payment/result`

## Важно про YooKassa webhook

На `localhost` YooKassa не сможет вызвать webhook напрямую.  
Поэтому для локального теста подтверждение оплаты можно делать кнопкой **«Проверить оплату»** в боте (проект сам сверит статус платежа в YooKassa API).

Для полностью автоматического подтверждения нужен публичный HTTPS URL, который принимает запросы на:
`/webhooks/yookassa`

## Переменные окружения (основные)

| Переменная | Зачем |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Токен Telegram-бота |
| `TELEGRAM_ADMIN_IDS` | Telegram ID админов (через запятую) |
| `YOOKASSA_SHOP_ID` | ID магазина YooKassa |
| `YOOKASSA_SECRET_KEY` | Секретный ключ YooKassa |
| `POSTGRES_DSN` | Подключение к PostgreSQL |
| `REDIS_URL` | Подключение к Redis |
| `KAFKA_BOOTSTRAP_SERVERS` | Адрес Kafka |
| `APP_BRAND` | Название бренда в интерфейсе |
| `SUPPORT_USERNAME` / `SUPPORT_URL` | Контакты поддержки |

Полный список — в `.env.example`.

## Структура проекта

```text
app/
├── api/            # FastAPI роуты (v1/admin/webhooks/web)
├── bot/            # Telegram bot (handlers, UI, запуск)
├── core/           # config, db, redis, logging, security
├── modules/        # бизнес-логика (catalog/orders/payments/access/...)
├── workers/        # фоновые процессы
└── main.py         # FastAPI app
db/                 # SQL-схема
deploy/             # docker-compose
docs/               # ТЗ и техническая документация
scripts/            # seed / demo / утилиты
tests/              # тесты
```

## Ограничения текущей версии (MVP)

- нет публичного деплоя/домена в комплекте (локальный запуск);
- webhook YooKassa на localhost не приходит без туннеля/публичного HTTPS;
- выдача доступа реализована как базовый каркас (под конкретный продукт нужно подключить финальную механику: канал/файлы/ключи);
- часть production-задач (мониторинг, бэкапы, CI/CD-пайплайн деплоя) требует донастройки под конкретную среду.

## Документация

- [Техническое задание](docs/01-tz.md)
- [Архитектура](docs/02-architecture.md)
- [Модель данных](docs/03-data-model.md)
- [API](docs/04-api.md)
- [События](docs/05-events.md)
- [Безопасность](docs/06-security-legal.md)
- [Roadmap](docs/07-roadmap.md)
- [Тестирование и запуск](docs/08-testing-ops.md)

## Лицензия

Проект распространяется по лицензии MIT. См. файл [LICENSE](LICENSE).
