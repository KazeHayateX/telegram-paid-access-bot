# 04. REST API

Базовый URL: `https://api.example.com`
Версия: `/api/v1`
Формат: JSON, `snake_case`.
Время: ISO 8601 UTC.

## 1. Соглашения

### Авторизация
- Mini App: `Authorization: Bearer <access_token>`, токен получен обменом Telegram `initData`.
- Web: телефон + OTP → тот же JWT.
- Админка: отдельная cookie-сессия + TOTP (CSRF-защита обязательна).
- Access-токен: 15 минут. Refresh: 30 дней, ротация, отзыв при logout.

### Заголовки
| Заголовок | Назначение |
|---|---|
| `Authorization` | Bearer-токен |
| `Idempotency-Key` | обязателен для `POST /orders`, `POST /refunds` |
| `X-Request-Id` | корреляция (генерируется, если нет) |
| `Accept-Language` | ru/en (v1 — ru) |

### Ошибки
```json
{
  "error": {
    "code": "payment_not_found",
    "message": "Платёж не найден",
    "details": {},
    "request_id": "req_01H..."
  }
}
```

| HTTP | Код | Когда |
|---|---|---|
| 400 | `validation_error` | неверные данные |
| 401 | `unauthorized` | нет/просрочен токен |
| 403 | `forbidden` | нет прав |
| 404 | `not_found` | объект не найден |
| 409 | `conflict` | дубль, неверный статус |
| 422 | `unprocessable` | бизнес-правило (например, промокод истёк) |
| 429 | `rate_limited` | превышен лимит |
| 502 | `provider_error` | ошибка ЮKassa/Telegram |
| 500 | `internal_error` | непредвиденное |

### Пагинация
Курсорная: `?limit=20&cursor=<opaque>` → `{"items": [...], "next_cursor": "..."}`.

### Идемпотентность
- Клиент передаёт `Idempotency-Key` (UUID).
- Сервер хранит ключ 24 часа и возвращает тот же ответ при повторе.
- Для платежей в ЮKassa — свой `Idempotence-Key` на каждую попытку.

## 2. Аутентификация

### POST /api/v1/auth/telegram
Обмен `initData` из Mini App на токены.

```json
{ "init_data": "query_id=...&user=%7B...%7D&auth_date=...&hash=..." }
```
```json
{
  "access_token": "eyJ...",
  "refresh_token": "eyJ...",
  "expires_in": 900,
  "user": { "id": "...", "first_name": "Иван", "role": "user" }
}
```

Проверка: HMAC-SHA256 от `WebAppData` + `bot_token`, сверка `auth_date` (не старше 24 ч).

### POST /api/v1/auth/otp/request
```json
{ "phone": "+79991234567" }
```
→ `204`. Лимит: 3 запроса / 15 мин / телефон, 10 / час / IP.

### POST /api/v1/auth/otp/verify
```json
{ "phone": "+79991234567", "code": "123456" }
```
→ токены (как выше). Код живёт 5 минут, 5 попыток.

### POST /api/v1/auth/refresh
```json
{ "refresh_token": "..." }
```
→ новая пара токенов (старый refresh инвалидируется).

### POST /api/v1/auth/logout
→ `204`, refresh-токен отозван.

### GET /api/v1/me
```json
{
  "id": "uuid",
  "telegram_id": 123456789,
  "first_name": "Иван",
  "phone": "+7999...",
  "email": null,
  "role": "user",
  "consent_at": "2026-12-12T10:00:00Z"
}
```

## 3. Каталог

### GET /api/v1/products
```json
{
  "items": [
    {
      "id": "uuid",
      "slug": "private-channel",
      "title": "Закрытый канал",
      "kind": "subscription",
      "price_minor": 99000,
      "currency": "RUB",
      "period_days": 30,
      "access_type": "channel",
      "short_description": "Доступ к закрытому каналу"
    }
  ],
  "next_cursor": null
}
```

### GET /api/v1/products/{slug}
Расширенная карточка: `description`, `terms`, `access_type`, `is_active`.
Неактивный товар → `404`.

## 4. Заказы и оплата

### POST /api/v1/orders
Создать заказ и платёж.

Заголовки: `Idempotency-Key: <uuid>`.

```json
{
  "product_id": "uuid",
  "promo_code": "SUMMER10",
  "email": "buyer@example.com",
  "phone": "+79991234567",
  "payment_method": "card"
}
```

`payment_method`: `card` | `sbp` | `saved` (для подписки — `saved` обязателен).

Ответ `201`:
```json
{
  "order": {
    "id": "uuid",
    "status": "pending",
    "amount_minor": 89100,
    "discount_minor": 9900,
    "currency": "RUB",
    "product_id": "uuid",
    "created_at": "2026-12-12T10:00:00Z"
  },
  "payment": {
    "id": "uuid",
    "status": "pending",
    "confirmation_url": "https://yoomoney.ru/checkout/payments/v2/contract?orderId=...",
    "confirmation_type": "redirect"
  }
}
```

Для СБП: `confirmation_type: "qr"`, `qr_data` — строка/ссылка для QR.

Ошибки: `409` при повторном ключе с другим телом, `422` промокод недействителен,
`502` провайдер недоступен (заказ остаётся `created`).

### GET /api/v1/orders
Список заказов пользователя (пагинация).

### GET /api/v1/orders/{id}
Карточка: заказ, платежи, доступ, чек (ссылка, если есть).

### POST /api/v1/orders/{id}/cancel
Отмена неоплаченного заказа. `409`, если уже оплачен.

### POST /api/v1/payments/{id}/refresh
Принудительная сверка с ЮKassa (для кнопки «Я оплатил»).
```json
{ "status": "succeeded", "order_status": "paid" }
```

## 5. Доступы

### GET /api/v1/entitlements
```json
{
  "items": [
    {
      "id": "uuid",
      "product_id": "uuid",
      "product_title": "Закрытый канал",
      "access_type": "channel",
      "status": "active",
      "expires_at": "2027-01-11T10:00:00Z"
    }
  ]
}
```

### POST /api/v1/entitlements/{id}/link
Новая invite-ссылка.
```json
{ "invite_link": "https://t.me/+AbCdEf...", "expires_at": "..." }
```
Ограничение: 3 запроса / сутки на доступ; иначе `429`.

### POST /api/v1/entitlements/{id}/file
Повторная отправка файла в Telegram (если доступ типа `file`).

## 6. Подписки

### GET /api/v1/subscriptions
```json
{
  "items": [
    {
      "id": "uuid",
      "product_id": "uuid",
      "status": "active",
      "auto_renew": true,
      "current_period_end": "2027-01-11T10:00:00Z",
      "cancel_at_period_end": false
    }
  ]
}
```

### POST /api/v1/subscriptions/{id}/cancel
```json
{ "at_period_end": true }
```
→ `200 { "status": "canceled", "access_until": "..." }`.

### POST /api/v1/subscriptions/{id}/resume
Отменить отложенную отмену (если период ещё идёт).

## 7. Админ-API

Все эндпоинты: `/api/admin`, требуют роль и CSRF-токен (для форм).

### Аутентификация
- `POST /admin/auth/login` — email + пароль → сессия + требование TOTP.
- `POST /admin/auth/totp` — код.
- `POST /admin/auth/logout`.

### Товары
| Метод | Путь | Описание |
|---|---|---|
| GET | `/admin/products` | список с фильтрами |
| POST | `/admin/products` | создать |
| GET | `/admin/products/{id}` | карточка |
| PATCH | `/admin/products/{id}` | изменить |
| DELETE | `/admin/products/{id}` | мягко удалить |
| POST | `/admin/products/{id}/keys` | загрузить пул ключей |
| GET | `/admin/products/{id}/keys?status=available` | остатки |

### Заказы
| Метод | Путь | Описание |
|---|---|---|
| GET | `/admin/orders` | поиск по id, email, telegram_id, статусу |
| GET | `/admin/orders/{id}` | детали + платежи + события |
| POST | `/admin/orders/{id}/refund` | возврат |
| POST | `/admin/orders/{id}/fulfill` | ручная выдача |
| POST | `/admin/orders/{id}/retry-payment-check` | сверка с провайдером |

Возврат:
```json
{ "amount_minor": 99000, "reason": "Запрос покупателя" }
```
Заголовок `Idempotency-Key` обязателен.

### Пользователи
| Метод | Путь | Описание |
|---|---|---|
| GET | `/admin/users` | поиск |
| GET | `/admin/users/{id}` | карточка, история |
| PATCH | `/admin/users/{id}` | блокировка, роль (owner) |

### Промокоды
`GET/POST /admin/promo-codes`, `PATCH /admin/promo-codes/{id}`,
`GET /admin/promo-codes/{id}/stats`.

### Аналитика
| Метод | Путь | Описание |
|---|---|---|
| GET | `/admin/stats/summary?from=&to=` | выручка, заказы, подписки |
| GET | `/admin/stats/timeseries?metric=revenue&granularity=day` | график |
| GET | `/admin/stats/funnel?from=&to=` | воронка |

### Аудит
`GET /admin/audit?actor=&entity=&from=&to=` — только чтение.

## 8. Вебхуки

### POST /webhooks/yookassa
Заголовки проверяются по IP-диапазонам ЮKassa (см. документацию провайдера).

Тело:
```json
{
  "type": "notification",
  "event": "payment.succeeded",
  "object": {
    "id": "2d1b...",
    "status": "succeeded",
    "amount": { "value": "990.00", "currency": "RUB" },
    "metadata": { "order_id": "uuid", "payment_id": "uuid" }
  }
}
```

Алгоритм:
1. Сохранить событие в `webhook_events` (уникальность по `provider + event id`).
2. Ответить `200` быстро.
3. Асинхронно: `GET /v3/payments/{id}` → сверить сумму, валюту, metadata, статус.
4. Обновить заказ/платёж в транзакции + записать outbox-событие.
5. При ошибке — ретрай из очереди; исходное событие остаётся в БД.

События: `payment.succeeded`, `payment.canceled`, `payment.waiting_for_capture`,
`refund.succeeded`.

### POST /webhooks/telegram/{secret}
Секрет — в заголовке `X-Telegram-Bot-Api-Secret-Token`, сверяется с конфигом.
Обновления обрабатываются aiogram.

## 9. Служебные

| Метод | Путь | Описание |
|---|---|---|
| GET | `/healthz` | liveness, 200 если процесс жив |
| GET | `/readyz` | readiness: БД, Redis, Kafka |
| GET | `/metrics` | Prometheus |
| GET | `/openapi.json` | OpenAPI 3.1 |

## 10. Пример полного цикла (curl)

```bash
# 1. Создать заказ
curl -X POST https://api.example.com/api/v1/orders \
  -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: 6f1c2b9e-..." \
  -H "Content-Type: application/json" \
  -d '{"product_id":"...","payment_method":"card","email":"buyer@example.com"}'

# 2. Открыть confirmation_url и оплатить тестовой картой 5555 5555 5555 4477

# 3. Проверить статус
curl https://api.example.com/api/v1/orders/<order_id> \
  -H "Authorization: Bearer $TOKEN"

# 4. Получить доступ
curl https://api.example.com/api/v1/entitlements \
  -H "Authorization: Bearer $TOKEN"
```
