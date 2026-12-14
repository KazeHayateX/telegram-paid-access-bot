# 03. Модель данных

Источник истины — PostgreSQL. Полный DDL: [`db/schema.sql`](../db/schema.sql).

## 1. ERD (упрощённо)

```
users 1───N orders 1───N payments 1───N refunds
  │           │
  │           └──1 entitlements (order_id unique)
  │
  ├───N subscriptions 1───N subscription_attempts
  │           │
  │           └──1 entitlements (по подписке)
  │
  └───N notifications

products 1───N orders
products 1───N product_keys
products 1───N product_access_rules
products 1───N subscriptions

promo_codes 1───N promo_redemptions

outbox (события)
webhook_events (сырые вебхуки)
processed_events (идемпотентность консьюмеров)
audit_log
analytics_daily
```

## 2. Принципы

1. **Деньги** — `BIGINT` в копейках, валюта — `CHAR(3)`.
2. **Время** — `TIMESTAMPTZ`, в UTC; отображение в Europe/Moscow.
3. **Идентификаторы** — UUID v4 (`gen_random_uuid()`), внешние ID провайдера — `TEXT`.
4. **Мягкое удаление** — только у `products` (`deleted_at`), остальное — статусы.
5. **JSONB** — только для «сырых» ответов провайдера и метаданных, не для бизнес-полей.
6. **Инварианты важнее триггеров** — проверяются в сервисном слое + уникальные индексы.

## 3. Таблицы

### users
Пользователь платформы.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| telegram_id | BIGINT UNIQUE NULL | ID в Telegram |
| username | TEXT NULL | @username |
| first_name, last_name | TEXT NULL | |
| phone | TEXT UNIQUE NULL | E.164, для чека и OTP |
| email | TEXT NULL | для чека (индекс lower(email)) |
| role | TEXT | user / support / admin / owner |
| status | TEXT | active / blocked / deleted |
| locale | TEXT | ru (по умолчанию) |
| consent_at | TIMESTAMPTZ NULL | согласие с офертой/ПДн |
| created_at, updated_at | TIMESTAMPTZ | |

Индексы: `telegram_id`, `phone`, `lower(email)`, `role`.

### products
Товар/тариф.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| slug | TEXT UNIQUE | человекочитаемый идентификатор |
| title | TEXT | |
| description | TEXT | markdown |
| kind | TEXT | one_time / subscription |
| price_minor | BIGINT | цена в копейках |
| currency | CHAR(3) | RUB |
| period_days | INT NULL | для подписки (30) |
| access_type | TEXT | channel / file / key |
| is_active | BOOLEAN | |
| sort_order | INT | |
| metadata | JSONB | доп. поля |
| created_at, updated_at, deleted_at | TIMESTAMPTZ | |

Правила: `kind=subscription` ⇒ `period_days IS NOT NULL`; `price_minor > 0`.

### product_access_rules
Как выдавать доступ.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| product_id | UUID FK | |
| access_type | TEXT | channel / file / key |
| config | JSONB | `{channel_id, invite_ttl_hours}` / `{file_id, caption}` / `{}` |
| created_at | TIMESTAMPTZ | |

Один товар — одно правило в v1 (уникальный индекс `product_id`).

### product_keys
Пул ключей для `access_type=key`.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| product_id | UUID FK | |
| value | TEXT | сам ключ |
| status | TEXT | available / reserved / used |
| entitlement_id | UUID NULL | кому выдан |
| used_at | TIMESTAMPTZ NULL | |
| created_at | TIMESTAMPTZ | |
| UNIQUE(product_id, value) | | |

### orders
Заказ.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| user_id | UUID FK | |
| product_id | UUID FK | |
| status | TEXT | created / pending / paid / fulfilled / canceled / refunded / failed |
| amount_minor | BIGINT | итоговая сумма |
| discount_minor | BIGINT | скидка |
| currency | CHAR(3) | |
| promo_code_id | UUID NULL | |
| customer_email | TEXT NULL | для чека |
| customer_phone | TEXT NULL | |
| idempotency_key | TEXT | ключ от клиента |
| created_at, updated_at, paid_at, fulfilled_at, canceled_at | TIMESTAMPTZ | |
| UNIQUE(user_id, idempotency_key) | | |

Индексы: `(user_id, created_at DESC)`, `(status, created_at)`, `product_id`.

### payments
Попытка оплаты.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| order_id | UUID FK | |
| provider | TEXT | yookassa |
| provider_payment_id | TEXT UNIQUE NULL | ID в ЮKassa |
| status | TEXT | pending / waiting_for_capture / succeeded / canceled / refunded |
| amount_minor | BIGINT | |
| currency | CHAR(3) | |
| confirmation_url | TEXT NULL | ссылка на оплату |
| payment_method_id | TEXT NULL | сохранённый метод |
| idempotence_key | TEXT UNIQUE | UUID |
| is_recurring | BOOLEAN | |
| raw | JSONB | ответ провайдера |
| created_at, updated_at, succeeded_at | TIMESTAMPTZ | |

Индексы: `order_id`, `status`, `provider_payment_id`.

### refunds
Возврат.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| payment_id | UUID FK | |
| provider_refund_id | TEXT UNIQUE NULL | |
| amount_minor | BIGINT | |
| status | TEXT | pending / succeeded / canceled |
| reason | TEXT | |
| idempotence_key | TEXT UNIQUE | |
| created_by | UUID NULL | админ |
| created_at, updated_at | TIMESTAMPTZ | |

Правило: сумма всех успешных возвратов ≤ сумма платежа.

### subscriptions
Подписка.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| user_id, product_id | UUID FK | |
| status | TEXT | active / past_due / canceled / expired |
| auto_renew | BOOLEAN | |
| payment_method_id | TEXT NULL | для списаний |
| current_period_start, current_period_end | TIMESTAMPTZ | |
| cancel_at_period_end | BOOLEAN | |
| canceled_at, created_at, updated_at | TIMESTAMPTZ | |

Частичный уникальный индекс: одна активная/просроченная подписка на пару
`(user_id, product_id)`.

### subscription_attempts
Попытки списания (для dunning и аудита).

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| subscription_id | UUID FK | |
| attempt_no | INT | 1..N |
| status | TEXT | pending / succeeded / failed |
| payment_id | UUID NULL | |
| error_code | TEXT NULL | |
| scheduled_at, executed_at | TIMESTAMPTZ | |

### entitlements
Право доступа.

| Поле | Тип | Описание |
|---|---|---|
| id | UUID PK | |
| user_id, product_id | UUID FK | |
| order_id | UUID UNIQUE NULL | для разовой покупки |
| subscription_id | UUID NULL | для подписки |
| access_type | TEXT | channel / file / key |
| status | TEXT | pending / active / expired / revoked |
| channel_id | BIGINT NULL | |
| invite_link | TEXT NULL | |
| invite_link_expires_at | TIMESTAMPTZ NULL | |
| key_id | UUID NULL | |
| granted_at, expires_at, revoked_at | TIMESTAMPTZ NULL | |
| created_at, updated_at | TIMESTAMPTZ | |

Инварианты:
- `order_id` уникален ⇒ одна выдача на заказ;
- частичный уникальный индекс активного доступа `(user_id, product_id) WHERE status='active'`;
- для подписки `expires_at = current_period_end`.

### promo_codes / promo_redemptions

| promo_codes | |
|---|---|
| id | UUID PK |
| code | TEXT UNIQUE (upper) |
| kind | percent / fixed |
| value | INT (процент или копейки) |
| max_uses | INT NULL |
| used_count | INT |
| valid_from, valid_until | TIMESTAMPTZ NULL |
| product_id | UUID NULL |
| is_active | BOOLEAN |
| created_at | TIMESTAMPTZ |

| promo_redemptions | |
|---|---|
| id | UUID PK |
| promo_code_id, user_id, order_id | UUID |
| created_at | TIMESTAMPTZ |
| UNIQUE(promo_code_id, user_id), UNIQUE(order_id) | |

### notifications
Очередь/история уведомлений.

| Поле | Тип |
|---|---|
| id | UUID PK |
| user_id | UUID FK |
| type | TEXT (payment_succeeded, access_granted, renewal_soon, …) |
| channel | TEXT (telegram / email) |
| payload | JSONB |
| status | TEXT (pending / sent / failed) |
| attempts | INT |
| sent_at, created_at | TIMESTAMPTZ |

### outbox
События для Kafka.

| Поле | Тип |
|---|---|
| id | UUID PK |
| aggregate_type | TEXT |
| aggregate_id | UUID |
| event_type | TEXT |
| payload | JSONB |
| occurred_at | TIMESTAMPTZ |
| published_at | TIMESTAMPTZ NULL |
| attempts | INT |
| last_error | TEXT NULL |

Индекс: `(occurred_at) WHERE published_at IS NULL`.

### webhook_events
Сырые входящие вебхуки (аудит и защита от повторов).

| Поле | Тип |
|---|---|
| id | UUID PK |
| provider | TEXT |
| external_event_id | TEXT |
| payload | JSONB |
| received_at, processed_at | TIMESTAMPTZ |
| status | TEXT (received / processed / failed) |
| UNIQUE(provider, external_event_id) | |

### processed_events
Идемпотентность консьюмеров.

| Поле | Тип |
|---|---|
| consumer | TEXT |
| event_id | UUID |
| processed_at | TIMESTAMPTZ |
| PRIMARY KEY(consumer, event_id) | |

### audit_log
Действия администраторов.

| Поле | Тип |
|---|---|
| id | BIGSERIAL PK |
| actor_id | UUID NULL |
| actor_role | TEXT |
| action | TEXT |
| entity_type | TEXT |
| entity_id | TEXT |
| before, after | JSONB |
| ip | INET |
| user_agent | TEXT |
| created_at | TIMESTAMPTZ |

### analytics_daily
Агрегаты по дням (обновляет консьюмер).

| Поле | Тип |
|---|---|
| day | DATE |
| product_id | UUID |
| views | INT |
| checkouts | INT |
| paid_orders | INT |
| revenue_minor | BIGINT |
| refunds_minor | BIGINT |
| active_subs | INT |
| PRIMARY KEY(day, product_id) | |

### app_settings
| key TEXT PK | value JSONB | updated_at TIMESTAMPTZ |

## 4. Жизненные циклы

### Заказ
```
created → pending → paid → fulfilled
   │         │
   │         └→ canceled (таймаут/отказ)
   └→ failed
paid/fulfilled → refunded
```

### Платёж
```
pending → waiting_for_capture → succeeded
   │              │
   └→ canceled    └→ canceled
succeeded → refunded (частично/полностью)
```

### Подписка
```
active → past_due → expired
   │        │
   │        └→ active (успешный dunning)
   └→ canceled (в конце периода/сразу)
```

### Доступ
```
pending → active → expired
              └→ revoked (возврат/блокировка)
```

## 5. Миграции

- Все изменения схемы — через Alembic, ревью каждой миграции.
- Миграции обратносовместимые: сначала добавить, потом заполнить, потом удалить.
- Долгие операции — отдельными миграциями с `CONCURRENTLY` для индексов.
- Тест миграций: поднять пустую БД, применить с нуля, затем откатить последнюю.
