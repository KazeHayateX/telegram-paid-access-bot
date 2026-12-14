-- Paid Access — схема PostgreSQL 16
-- Применять через Alembic; файл — эталон для сверки и ручной инициализации.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Автообновление updated_at
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ============================================================
-- Пользователи
-- ============================================================
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    telegram_id     BIGINT UNIQUE,
    username        TEXT,
    first_name      TEXT,
    last_name       TEXT,
    phone           TEXT UNIQUE,
    email           TEXT,
    role            TEXT NOT NULL DEFAULT 'user'
                    CHECK (role IN ('user', 'support', 'admin', 'owner')),
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'blocked', 'deleted')),
    locale          TEXT NOT NULL DEFAULT 'ru',
    consent_at      TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX users_email_lower_idx ON users (lower(email));
CREATE INDEX users_role_idx ON users (role);

CREATE TRIGGER users_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ============================================================
-- Каталог
-- ============================================================
CREATE TABLE products (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug            TEXT NOT NULL UNIQUE,
    title           TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    kind            TEXT NOT NULL CHECK (kind IN ('one_time', 'subscription')),
    price_minor     BIGINT NOT NULL CHECK (price_minor > 0),
    currency        CHAR(3) NOT NULL DEFAULT 'RUB',
    period_days     INTEGER CHECK (period_days IS NULL OR period_days > 0),
    access_type     TEXT NOT NULL CHECK (access_type IN ('channel', 'file', 'key')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ,
    CONSTRAINT products_subscription_period
        CHECK (kind <> 'subscription' OR period_days IS NOT NULL)
);

CREATE INDEX products_active_idx ON products (is_active, sort_order)
    WHERE deleted_at IS NULL;

CREATE TRIGGER products_updated_at
    BEFORE UPDATE ON products
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE product_access_rules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id      UUID NOT NULL UNIQUE REFERENCES products(id) ON DELETE CASCADE,
    access_type     TEXT NOT NULL CHECK (access_type IN ('channel', 'file', 'key')),
    config          JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE product_keys (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id      UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    value           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'available'
                    CHECK (status IN ('available', 'reserved', 'used')),
    entitlement_id  UUID, -- FK добавляется после создания entitlements
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, value)
);

CREATE INDEX product_keys_available_idx
    ON product_keys (product_id)
    WHERE status = 'available';

-- ============================================================
-- Заказы и платежи
-- ============================================================
CREATE TABLE orders (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id),
    product_id      UUID NOT NULL REFERENCES products(id),
    status          TEXT NOT NULL DEFAULT 'created'
                    CHECK (status IN ('created', 'pending', 'paid', 'fulfilled',
                                      'canceled', 'refunded', 'failed')),
    amount_minor    BIGINT NOT NULL CHECK (amount_minor > 0),
    discount_minor  BIGINT NOT NULL DEFAULT 0 CHECK (discount_minor >= 0),
    currency        CHAR(3) NOT NULL DEFAULT 'RUB',
    promo_code_id   UUID, -- FK добавляется после создания promo_codes
    customer_email  TEXT,
    customer_phone  TEXT,
    idempotency_key TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    paid_at         TIMESTAMPTZ,
    fulfilled_at    TIMESTAMPTZ,
    canceled_at     TIMESTAMPTZ,
    UNIQUE (user_id, idempotency_key)
);

CREATE INDEX orders_user_idx ON orders (user_id, created_at DESC);
CREATE INDEX orders_status_idx ON orders (status, created_at);
CREATE INDEX orders_product_idx ON orders (product_id);

CREATE TRIGGER orders_updated_at
    BEFORE UPDATE ON orders
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE payments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id            UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL DEFAULT 'yookassa',
    provider_payment_id TEXT UNIQUE,
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'waiting_for_capture',
                                          'succeeded', 'canceled', 'refunded')),
    amount_minor        BIGINT NOT NULL CHECK (amount_minor > 0),
    currency            CHAR(3) NOT NULL DEFAULT 'RUB',
    confirmation_url    TEXT,
    payment_method_id   TEXT,
    idempotence_key     TEXT NOT NULL UNIQUE,
    is_recurring        BOOLEAN NOT NULL DEFAULT FALSE,
    raw                 JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    succeeded_at        TIMESTAMPTZ
);

CREATE INDEX payments_order_idx ON payments (order_id);
CREATE INDEX payments_status_idx ON payments (status);

CREATE TRIGGER payments_updated_at
    BEFORE UPDATE ON payments
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE refunds (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    payment_id          UUID NOT NULL REFERENCES payments(id),
    provider_refund_id  TEXT UNIQUE,
    amount_minor        BIGINT NOT NULL CHECK (amount_minor > 0),
    status              TEXT NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'succeeded', 'canceled')),
    reason              TEXT,
    idempotence_key     TEXT NOT NULL UNIQUE,
    created_by          UUID REFERENCES users(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX refunds_payment_idx ON refunds (payment_id);

CREATE TRIGGER refunds_updated_at
    BEFORE UPDATE ON refunds
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ============================================================
-- Подписки
-- ============================================================
CREATE TABLE subscriptions (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id               UUID NOT NULL REFERENCES users(id),
    product_id            UUID NOT NULL REFERENCES products(id),
    status                TEXT NOT NULL DEFAULT 'active'
                          CHECK (status IN ('active', 'past_due', 'canceled', 'expired')),
    auto_renew            BOOLEAN NOT NULL DEFAULT TRUE,
    payment_method_id     TEXT,
    current_period_start  TIMESTAMPTZ NOT NULL,
    current_period_end    TIMESTAMPTZ NOT NULL,
    cancel_at_period_end  BOOLEAN NOT NULL DEFAULT FALSE,
    canceled_at           TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (current_period_end > current_period_start)
);

CREATE UNIQUE INDEX subscriptions_one_active_idx
    ON subscriptions (user_id, product_id)
    WHERE status IN ('active', 'past_due');

CREATE INDEX subscriptions_period_end_idx ON subscriptions (current_period_end)
    WHERE status IN ('active', 'past_due');

CREATE TRIGGER subscriptions_updated_at
    BEFORE UPDATE ON subscriptions
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE subscription_attempts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subscription_id UUID NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
    attempt_no      INTEGER NOT NULL CHECK (attempt_no > 0),
    status          TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'succeeded', 'failed')),
    payment_id      UUID REFERENCES payments(id),
    error_code      TEXT,
    scheduled_at    TIMESTAMPTZ NOT NULL,
    executed_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (subscription_id, attempt_no)
);

-- ============================================================
-- Доступ
-- ============================================================
CREATE TABLE entitlements (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID NOT NULL REFERENCES users(id),
    product_id              UUID NOT NULL REFERENCES products(id),
    order_id                UUID UNIQUE REFERENCES orders(id),
    subscription_id         UUID REFERENCES subscriptions(id),
    access_type             TEXT NOT NULL CHECK (access_type IN ('channel', 'file', 'key')),
    status                  TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'active', 'expired', 'revoked')),
    channel_id              BIGINT,
    invite_link             TEXT,
    invite_link_expires_at  TIMESTAMPTZ,
    key_id                  UUID REFERENCES product_keys(id),
    granted_at              TIMESTAMPTZ,
    expires_at              TIMESTAMPTZ,
    revoked_at              TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (order_id IS NOT NULL OR subscription_id IS NOT NULL)
);

-- Одна активная выдача на пару пользователь+товар
CREATE UNIQUE INDEX entitlements_one_active_idx
    ON entitlements (user_id, product_id)
    WHERE status = 'active';

-- Один ключ — одна выдача
CREATE UNIQUE INDEX entitlements_key_unique_idx
    ON entitlements (key_id)
    WHERE key_id IS NOT NULL;

CREATE INDEX entitlements_user_idx ON entitlements (user_id, status);
CREATE INDEX entitlements_expiry_idx ON entitlements (expires_at)
    WHERE status = 'active';

CREATE TRIGGER entitlements_updated_at
    BEFORE UPDATE ON entitlements
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE product_keys
    ADD CONSTRAINT product_keys_entitlement_fk
    FOREIGN KEY (entitlement_id) REFERENCES entitlements(id);

-- ============================================================
-- Промокоды
-- ============================================================
CREATE TABLE promo_codes (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code        TEXT NOT NULL UNIQUE,
    kind        TEXT NOT NULL CHECK (kind IN ('percent', 'fixed')),
    value       INTEGER NOT NULL CHECK (value > 0),
    max_uses    INTEGER CHECK (max_uses IS NULL OR max_uses > 0),
    used_count  INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    valid_from  TIMESTAMPTZ,
    valid_until TIMESTAMPTZ,
    product_id  UUID REFERENCES products(id),
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT promo_percent_max CHECK (kind <> 'percent' OR value <= 100),
    CONSTRAINT promo_period CHECK (valid_until IS NULL OR valid_from IS NULL
                                   OR valid_until > valid_from)
);

CREATE TABLE promo_redemptions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    promo_code_id   UUID NOT NULL REFERENCES promo_codes(id),
    user_id         UUID NOT NULL REFERENCES users(id),
    order_id        UUID NOT NULL UNIQUE REFERENCES orders(id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (promo_code_id, user_id)
);

ALTER TABLE orders
    ADD CONSTRAINT orders_promo_fk
    FOREIGN KEY (promo_code_id) REFERENCES promo_codes(id);

-- ============================================================
-- Уведомления
-- ============================================================
CREATE TABLE notifications (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id),
    type        TEXT NOT NULL,
    channel     TEXT NOT NULL DEFAULT 'telegram'
                CHECK (channel IN ('telegram', 'email')),
    payload     JSONB NOT NULL DEFAULT '{}'::jsonb,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'sent', 'failed')),
    attempts    INTEGER NOT NULL DEFAULT 0,
    sent_at     TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX notifications_pending_idx
    ON notifications (created_at)
    WHERE status = 'pending';

-- ============================================================
-- События и идемпотентность
-- ============================================================
CREATE TABLE outbox (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregate_type  TEXT NOT NULL,
    aggregate_id    UUID NOT NULL,
    event_type      TEXT NOT NULL,
    payload         JSONB NOT NULL DEFAULT '{}'::jsonb,
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    published_at    TIMESTAMPTZ,
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_error      TEXT
);

CREATE INDEX outbox_pending_idx
    ON outbox (occurred_at)
    WHERE published_at IS NULL;

CREATE TABLE webhook_events (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider           TEXT NOT NULL,
    external_event_id  TEXT NOT NULL,
    payload            JSONB NOT NULL,
    received_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    processed_at       TIMESTAMPTZ,
    status             TEXT NOT NULL DEFAULT 'received'
                       CHECK (status IN ('received', 'processed', 'failed')),
    UNIQUE (provider, external_event_id)
);

CREATE TABLE processed_events (
    consumer      TEXT NOT NULL,
    event_id      UUID NOT NULL,
    processed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (consumer, event_id)
);

-- ============================================================
-- Аудит и аналитика
-- ============================================================
CREATE TABLE audit_log (
    id           BIGSERIAL PRIMARY KEY,
    actor_id     UUID REFERENCES users(id),
    actor_role   TEXT,
    action       TEXT NOT NULL,
    entity_type  TEXT NOT NULL,
    entity_id    TEXT,
    before       JSONB,
    after        JSONB,
    ip           INET,
    user_agent   TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX audit_log_created_idx ON audit_log (created_at DESC);
CREATE INDEX audit_log_entity_idx ON audit_log (entity_type, entity_id);

CREATE TABLE analytics_daily (
    day             DATE NOT NULL,
    product_id      UUID NOT NULL REFERENCES products(id),
    views           INTEGER NOT NULL DEFAULT 0,
    checkouts       INTEGER NOT NULL DEFAULT 0,
    paid_orders     INTEGER NOT NULL DEFAULT 0,
    revenue_minor   BIGINT NOT NULL DEFAULT 0,
    refunds_minor   BIGINT NOT NULL DEFAULT 0,
    active_subs     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, product_id)
);

CREATE TABLE app_settings (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMIT;
