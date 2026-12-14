# 02. Архитектура

## 1. Контекст (C4, уровень 1)

```
        ┌──────────────┐        ┌──────────────┐
        │  Покупатель  │        │    Админ     │
        └──────┬───────┘        └──────┬───────┘
               │ Telegram / Web        │ Web + 2FA
               ▼                       ▼
        ┌──────────────────────────────────────┐
        │            Paid Access               │
        │  каталог, оплата, доступ, подписки   │
        └───┬──────────┬──────────┬────────────┘
            │          │          │
            ▼          ▼          ▼
       ┌─────────┐ ┌────────┐ ┌──────────────┐
       │ ЮKassa  │ │Telegram│ │  Kafka/БД    │
       │ оплата  │ │ Bot API│ │  события     │
       └─────────┘ └────────┘ └──────────────┘
```

Внешние системы:
- **ЮKassa** — приём платежей, возвраты, чеки.
- **Telegram Bot API** — бот, каналы, invite-ссылки, Mini App.
- **SMS-провайдер** — OTP для веб-версии (P1).
- **Sentry / Prometheus / Grafana** — наблюдаемость.

## 2. Контейнеры (уровень 2)

```
                         ┌─────────────┐
          HTTPS          │   Nginx /   │
   ┌────────────────────▶│   Traefik   │
   │                     └──────┬──────┘
   │                            │
   │        ┌───────────────────┼────────────────────┐
   │        ▼                   ▼                    ▼
   │  ┌───────────┐       ┌───────────┐       ┌────────────┐
   │  │   web     │       │    bot    │       │  worker(s) │
   │  │ FastAPI   │       │ aiogram 3 │       │ consumers  │
   │  │ REST+admin│       │ webhook   │       │ + scheduler│
   │  └─────┬─────┘       └─────┬─────┘       └─────┬──────┘
   │        │                   │                   │
   │        └───────────┬───────┴───────────┬───────┘
   │                    ▼                   ▼
   │             ┌────────────┐      ┌────────────┐
   │             │ PostgreSQL │      │   Redis    │
   │             └─────┬──────┘      └────────────┘
   │                   │
   │             ┌─────▼──────┐      ┌────────────┐
   │             │   Outbox   │─────▶│   Kafka    │
   │             └────────────┘      └─────┬──────┘
   │                                       │
   │             ┌─────────────────────────┘
   │             ▼
   │      ┌──────────────┐
   └─────▶│  Потребители │  access / notify / analytics
          └──────────────┘
```

### 2.1 Процессы

| Процесс | Ответственность | Масштабирование |
|---|---|---|
| **web** | REST API для Mini App/Web, админ-панель, вебхуки ЮKassa и Telegram, раздача статики | горизонтально, stateless |
| **bot** | aiogram 3, вебхук Telegram, меню, deep links, отправка сообщений | горизонтально, но один webhook-URL |
| **worker** | консьюмеры Kafka: выдача доступа, уведомления, аналитика; outbox-паблишер | по числу партиций |
| **scheduler** | cron: продления, dunning, истечения, сверка платежей, сводки | singleton с блокировкой в Redis/БД |

> **Почему не 10 микросервисов.** Для v1 это модульный монолит: один репозиторий,
> общие модули, но разные процессы. Границы модулей соблюдаются через пакеты и
> события. Выделение в отдельные сервисы возможно позже без переписывания логики.

### 2.2 Модули кода

```
app/
├── api/                 # HTTP-роутеры
│   ├── v1/              # публичный API
│   ├── admin/           # админ-API + UI
│   └── webhooks/        # юкасса, телеграм
├── bot/                 # aiogram: хэндлеры, клавиатуры, мидлвари
├── core/
│   ├── config.py        # pydantic-settings
│   ├── db.py            # engine, session
│   ├── security.py      # JWT, initData, TOTP
│   ├── events.py        # outbox write, envelope
│   ├── kafka.py         # producer/consumer
│   ├── redis.py
│   ├── logging.py       # structlog
│   └── errors.py
├── modules/
│   ├── identity/        # users, auth, OTP
│   ├── catalog/         # products, access rules, keys
│   ├── ordering/        # orders, promo
│   ├── payments/        # yookassa, webhooks, refunds
│   ├── subscriptions/   # periods, dunning
│   ├── access/          # entitlements, invite links
│   ├── notifications/   # шаблоны, отправка
│   ├── analytics/       # агрегаты
│   └── audit/           # журнал действий
├── workers/             # consumer entrypoints, outbox publisher
├── scheduler/           # cron jobs
└── admin/               # Jinja2 + HTMX шаблоны
```

Правила:
- модуль не импортирует внутренности другого модуля — только его `service`/`schemas`;
- межмодульное взаимодействие — через сервисы или события;
- транзакция = один агрегат; побочные эффекты — через outbox.

## 3. Поток разовой покупки

```
Клиент        web                 PostgreSQL        ЮKassa         Kafka        worker
  │            │                     │                │              │            │
  │ POST /orders                     │                │              │            │
  ├───────────▶│ BEGIN               │                │              │            │
  │            ├─ INSERT order ─────▶│                │              │            │
  │            ├─ INSERT payment ───▶│                │              │            │
  │            ├─ outbox: order.created              │              │            │
  │            ├─ COMMIT ───────────▶│                │              │            │
  │            │ POST /v3/payments ──────────────────▶│              │            │
  │            │◀──── confirmation_url ───────────────│              │            │
  │◀─ ссылка ──│                     │                │              │            │
  │                                                       │              │            │
  │ оплата ─────────────────────────────────────────────▶│              │            │
  │                                                       │ webhook      │            │
  │                                       POST /webhooks/yookassa ◀─────│            │
  │            │ GET /v3/payments/{id} ───────────────▶│              │            │
  │            │◀──── succeeded ───────────────────────│              │            │
  │            ├─ UPDATE order=paid, payment=succeeded │              │            │
  │            ├─ outbox: payment.succeeded ──────────▶│──────────────▶│            │
  │            │ 200 OK                                │              │            │
  │            │                                       │              │ consume    │
  │            │                                       │              │───────────▶│
  │            │                                       │              │  grant     │
  │            │                                       │              │  access    │
  │◀──────────────── уведомление + ссылка ─────────────────────────────────────────│
```

## 4. Поток автопродления

```
scheduler → выбирает подписки, у которых period_end ≤ now + 24h
          → создаёт платёж с сохранённым payment_method_id
          → outbox: subscription.renewal_started
ЮKassa    → вебхук payment.succeeded / canceled
worker    → продлевает период + outbox: subscription.renewed
          → или dunning: subscription.payment_failed
```

## 5. Поток возврата

```
admin → POST /admin/orders/{id}/refund
      → проверка суммы и статуса
      → POST /v3/refunds (Idempotence-Key)
      → outbox: refund.requested
ЮKassa → вебхук refund.succeeded
worker → order=refunded, entitlement=revoked, уведомление
```

## 6. Технологический стек

| Слой | Технология | Версия | Обоснование |
|---|---|---|---|
| Язык | Python | 3.12 | async, экосистема |
| Бот | aiogram | 3.x | роутеры, FSM, мидлвари |
| HTTP | FastAPI | 0.11x | async, OpenAPI, Pydantic |
| ORM | SQLAlchemy | 2.x | async, зрелость |
| Миграции | Alembic | 1.x | стандарт |
| БД | PostgreSQL | 16 | транзакции, JSONB, надёжность |
| Кэш/локи | Redis | 7 | TTL, атомарные операции |
| События | Kafka | 3.x | журнал, несколько консьюмеров |
| Валидация | Pydantic | 2.x | схемы API и конфигов |
| Фронт | React + TypeScript + Vite | 18 | Mini App SDK, экосистема |
| UI | Tailwind CSS + shadcn/ui | — | скорость, консистентность |
| Состояние | TanStack Query | 5.x | кэш, ретраи |
| Админка | Jinja2 + HTMX | — | минимум JS, быстрый CRUD |
| Тесты | pytest, pytest-asyncio, testcontainers | — | изоляция |
| E2E | Playwright | — | Mini App/Web |
| Нагрузка | Locust | — | сценарии |
| Контейнеры | Docker, Docker Compose | — | локальная среда |
| CI | GitHub Actions | — | линт, тесты, сборка |
| Наблюдаемость | structlog, Prometheus, Grafana, Sentry | — | логи, метрики, ошибки |

## 7. Структура репозитория

```
paid-access/
├── app/                     # backend
├── frontend/                # Mini App + Web (React)
├── migrations/              # Alembic
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── docker/
│   ├── Dockerfile.web
│   ├── Dockerfile.bot
│   ├── Dockerfile.worker
│   └── nginx.conf
├── deploy/
│   ├── docker-compose.yml
│   ├── docker-compose.prod.yml
│   └── .env.example
├── docs/
├── db/schema.sql
├── pyproject.toml
└── README.md
```

## 8. Окружения

| Окружение | Назначение | Данные |
|---|---|---|
| **local** | разработка | docker compose, тестовый магазин, фейковый Телеграм |
| **staging** | приёмка | тестовый магазин, тестовый бот, реальные вебхуки |
| **production** | боевое | боевой магазин, боевой бот |

Правила:
- секреты только через env/secret manager, не в git;
- миграции применяются до старта новых подов;
- staging максимально похож на prod.

## 9. Отказоустойчивость

| Отказ | Поведение |
|---|---|
| ЮKassa недоступна | заказ создаётся, платёж ретраится; пользователь видит «попробуйте позже» |
| Вебхук потерян | планировщик каждые 5 мин сверяет `pending`-платежи |
| Kafka недоступна | outbox копит события, публикация возобновляется |
| Worker упал | консьюмер перезапускается, необработанные события остаются в топике |
| Redis недоступен | деградация: OTP/лимиты временно строже, бот работает без FSM-кэша |
| БД недоступна | сервис отдаёт 503, алерт |

## 10. Масштабирование

- web/bot — stateless, за балансировщиком;
- worker — по числу партиций Kafka (например, 12);
- PostgreSQL — индексы, партиционирование `outbox` и `audit_log` по месяцу (P1);
- Redis — один инстанс до 10k RPS, далее cluster;
- статика Mini App — CDN.

## 11. Архитектурные решения (ADR)

| ID | Решение | Альтернативы | Почему |
|---|---|---|---|
| ADR-01 | Модульный монолит | микросервисы | скорость разработки, меньше ops |
| ADR-02 | Outbox + Kafka | прямые вызовы | надёжность, повторная обработка |
| ADR-03 | ЮKassa | Robokassa, Тинькофф | зрелость, тестовый режим, СБП |
| ADR-04 | JWT + refresh | сессии в Redis | stateless API |
| ADR-05 | React SPA для Mini App | серверный рендер | Telegram SDK, UX |
| ADR-06 | Jinja2+HTMX для админки | отдельный SPA | быстрее, меньше кода |
