# 05. События: Outbox + Kafka

## 1. Зачем

После оплаты нужно независимо: выдать доступ, отправить уведомление, обновить
аналитику, сформировать отчёт. Прямые вызовы в одном обработчике превращают
вебхук в хрупкий монолит: упал отправщик сообщений — потерялась выдача.

**Решение:** бизнес-изменение и событие пишутся в одной транзакции (outbox),
отдельный процесс публикует события в Kafka, консьюмеры обрабатывают независимо
и идемпотентно.

## 2. Гарантии

| Свойство | Как обеспечивается |
|---|---|
| Событие не потеряется | outbox в транзакции с бизнес-данными |
| Доставка | at-least-once |
| Повторная обработка | идемпотентные консьюмеры + `processed_events` |
| Порядок по агрегату | ключ партиции = `aggregate_id` |
| Ошибки | ретраи с backoff → DLQ |
| Наблюдаемость | лаг консьюмеров, счётчики, алерты |

**Exactly-once не обещаем** — это дорого и не нужно. Вместо этого: at-least-once
+ идемпотентность на стороне потребителя.

## 3. Топик

| Параметр | Значение |
|---|---|
| Имя | `paid-access.events.v1` |
| Партиции | 12 (растёт вместе с нагрузкой) |
| Ключ | `aggregate_id` |
| Retention | 7 дней (аналитика — отдельный топик/хранилище) |
| Replication | 3 (prod) |
| DLQ | `paid-access.events.v1.dlq` |
| Компрессия | `lz4` |

Консьюмер-группы:
- `access-worker` — выдача/отзыв доступа;
- `notify-worker` — уведомления;
- `analytics-worker` — агрегаты;
- `audit-worker` — проекция журнала (P1).

## 4. Конверт события

```json
{
  "event_id": "0193f1c2-7d4e-7b2a-9c11-6f0e2a8b1234",
  "event_type": "payment.succeeded",
  "event_version": 1,
  "occurred_at": "2026-12-12T10:05:00Z",
  "producer": "web",
  "aggregate_type": "payment",
  "aggregate_id": "0f0e...",
  "correlation_id": "req_01H...",
  "causation_id": "evt_...",
  "payload": { }
}
```

Правила:
- `event_id` — UUID v7 (время + случайность), генерируется при записи в outbox;
- `event_version` — для эволюции схемы;
- `correlation_id` — сквозной ID запроса;
- `causation_id` — событие-причина (для цепочек).

## 5. Каталог событий

### payment.created
```json
{
  "payment_id": "uuid",
  "order_id": "uuid",
  "user_id": "uuid",
  "amount_minor": 99000,
  "currency": "RUB",
  "provider": "yookassa"
}
```

### payment.succeeded
```json
{
  "payment_id": "uuid",
  "order_id": "uuid",
  "user_id": "uuid",
  "product_id": "uuid",
  "amount_minor": 99000,
  "currency": "RUB",
  "provider_payment_id": "2d1b...",
  "is_recurring": false,
  "subscription_id": null
}
```
Потребители: access, notify, analytics.

### payment.canceled
```json
{ "payment_id": "uuid", "order_id": "uuid", "reason": "canceled_by_user" }
```

### order.paid
```json
{ "order_id": "uuid", "user_id": "uuid", "product_id": "uuid", "amount_minor": 99000 }
```

### order.canceled
```json
{ "order_id": "uuid", "reason": "timeout" }
```

### refund.succeeded
```json
{
  "refund_id": "uuid",
  "payment_id": "uuid",
  "order_id": "uuid",
  "amount_minor": 99000,
  "full": true
}
```
Потребители: access (отзыв), notify, analytics.

### subscription.created
```json
{
  "subscription_id": "uuid",
  "user_id": "uuid",
  "product_id": "uuid",
  "period_end": "2027-01-11T10:00:00Z"
}
```

### subscription.renewed
```json
{
  "subscription_id": "uuid",
  "payment_id": "uuid",
  "period_start": "2027-01-11T10:00:00Z",
  "period_end": "2027-02-10T10:00:00Z"
}
```

### subscription.renewal_failed
```json
{
  "subscription_id": "uuid",
  "attempt_no": 2,
  "error_code": "insufficient_funds",
  "next_attempt_at": "2027-01-14T10:00:00Z"
}
```

### subscription.canceled
```json
{ "subscription_id": "uuid", "at_period_end": true, "access_until": "..." }
```

### subscription.expired
```json
{ "subscription_id": "uuid", "user_id": "uuid", "product_id": "uuid" }
```

### access.granted
```json
{
  "entitlement_id": "uuid",
  "user_id": "uuid",
  "product_id": "uuid",
  "access_type": "channel",
  "order_id": "uuid",
  "expires_at": null
}
```

### access.revoked
```json
{
  "entitlement_id": "uuid",
  "user_id": "uuid",
  "reason": "refund",
  "order_id": "uuid"
}
```

### notification.requested
```json
{
  "notification_id": "uuid",
  "user_id": "uuid",
  "type": "payment_succeeded",
  "channel": "telegram",
  "payload": { "order_id": "uuid" }
}
```

### analytics.event (P1)
Событие для внешней аналитики (просмотр карточки, начало оформления).

## 6. Outbox-паблишер

Псевдокод:

```python
while True:
    batch = db.execute("""
        SELECT * FROM outbox
        WHERE published_at IS NULL
        ORDER BY occurred_at
        LIMIT 100
        FOR UPDATE SKIP LOCKED
    """)
    for row in batch:
        try:
            producer.send(topic, key=row.aggregate_id, value=envelope(row))
            mark_published(row.id)
        except Exception as e:
            record_attempt(row.id, e)   # attempts += 1, last_error
    commit()
    sleep(0.5)
```

Требования:
- несколько инстансов безопасно работают благодаря `SKIP LOCKED`;
- при сбое после `send`, но до `mark_published` событие уйдёт повторно —
  консьюмеры обязаны это пережить;
- метрики: `outbox_lag_seconds`, `outbox_pending_count`, `publish_errors_total`.

## 7. Консьюмер

```python
for msg in consumer:
    event = parse(msg.value)
    if is_processed(consumer_name, event.event_id):
        consumer.commit()
        continue
    with db.transaction():
        handle(event)                     # доменная логика
        mark_processed(consumer_name, event.event_id)
    consumer.commit()
```

Правила:
- обработка в транзакции вместе с отметкой `processed_events`;
- ошибки бизнес-логики → ретрай с экспоненциальной задержкой (1с, 5с, 30с, 5м);
- после N попыток → DLQ + алерт;
- `poison pill` не блокирует партицию;
- логи: `event_id`, `event_type`, `consumer`, `duration_ms`, `result`.

## 8. Идемпотентность выдачи (ключевое)

Выдача доступа:

```sql
INSERT INTO entitlements (id, user_id, product_id, order_id, status, ...)
VALUES (...)
ON CONFLICT (order_id) DO NOTHING;
```

Плюс уникальный индекс `entitlements(order_id)`. Даже если событие пришло
дважды или два консьюмера одновременно — доступ будет один.

## 9. Реплей

- Перечитать события за период: сбросить offset группы (только для
  идемпотентных консьюмеров).
- Для аналитики — пересчитать агрегаты из журнала событий.
- Реплей в prod — только по runbook, с уведомлением команды.

## 10. Схемы и эволюция

- Версионирование через `event_version`.
- Новые поля — опциональные, старые консьюмеры игнорируют.
- Удаление/переименование полей — только через новую версию события.
- (P1) Schema Registry (Avro/Protobuf) — при росте команды.
