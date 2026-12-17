-- RecallTech test database: the same tables and rules as production.
-- Used only by the automated tests. It DROPS everything first, so the
-- test runner refuses to use a database whose name doesn't contain "test".
DROP SCHEMA IF EXISTS public CASCADE;
CREATE SCHEMA public;

CREATE TABLE product_categories (
    category_id   serial PRIMARY KEY,
    category_key  varchar NOT NULL UNIQUE,
    category_name varchar NOT NULL UNIQUE,
    is_active     boolean NOT NULL DEFAULT true,
    created_at    timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE storage_locations (
    storage_id   serial PRIMARY KEY,
    storage_name varchar NOT NULL UNIQUE,
    description  text,
    is_active    boolean NOT NULL DEFAULT true,
    created_at   timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE devices (
    device_id        bigserial PRIMARY KEY,
    category         varchar NOT NULL REFERENCES product_categories (category_key),
    brand            varchar NOT NULL,
    model            varchar NOT NULL,
    colour           varchar,
    storage_capacity varchar,
    imei             varchar UNIQUE,
    serial_number    varchar UNIQUE,
    device_condition varchar NOT NULL CHECK (device_condition IN ('new', 'like_new', 'good', 'fair', 'poor')),
    status           varchar NOT NULL DEFAULT 'in_stock' CHECK (status IN ('in_stock', 'reserved', 'in_transit', 'sold')),
    purchase_price   numeric CHECK (purchase_price >= 0),
    asking_price     numeric CHECK (asking_price >= 0),
    storage_id       integer REFERENCES storage_locations,
    notes            text,
    image_path       text,
    record_type      varchar NOT NULL DEFAULT 'test' CHECK (record_type IN ('real', 'test')),
    created_at       timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE customers (
    customer_id     bigserial PRIMARY KEY,
    customer_name   varchar NOT NULL,
    customer_type   varchar NOT NULL CHECK (customer_type IN ('shopkeeper', 'individual')),
    shop_name       varchar,
    billing_address text,
    phone_number    varchar,
    notes           text,
    created_at      timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE sales (
    sale_id      bigserial PRIMARY KEY,
    customer_id  bigint REFERENCES customers,
    sale_channel varchar NOT NULL CHECK (sale_channel IN ('facebook', 'shopkeeper', 'direct', 'other')),
    sale_status  varchar NOT NULL DEFAULT 'pending' CHECK (sale_status IN ('pending', 'completed', 'cancelled')),
    total_amount numeric NOT NULL CHECK (total_amount >= 0),
    sold_at      timestamptz,
    notes        text,
    record_type  varchar NOT NULL DEFAULT 'unverified' CHECK (record_type IN ('real', 'test', 'unverified')),
    created_at   timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE sale_items (
    sale_item_id bigserial PRIMARY KEY,
    sale_id      bigint NOT NULL REFERENCES sales,
    device_id    bigint NOT NULL REFERENCES devices,
    sale_price   numeric NOT NULL CHECK (sale_price >= 0),
    CONSTRAINT unique_device_per_sale UNIQUE (sale_id, device_id)
);

CREATE TABLE device_events (
    event_id    bigserial PRIMARY KEY,
    device_id   bigint NOT NULL REFERENCES devices,
    event_type  varchar NOT NULL CHECK (event_type IN ('registered', 'listed', 'reserved', 'reservation_cancelled',
                                                       'sold', 'returned', 'moved', 'corrected')),
    description text,
    old_status  varchar,
    new_status  varchar,
    sale_id     bigint REFERENCES sales,
    event_time  timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE SEQUENCE real_invoice_number_seq;

CREATE TABLE real_invoices (
    invoice_id        bigserial PRIMARY KEY,
    sale_id           bigint NOT NULL UNIQUE REFERENCES sales ON DELETE RESTRICT,
    invoice_number    text UNIQUE DEFAULT ('RT-TEST-' || lpad(nextval('real_invoice_number_seq')::text, 4, '0')),
    seller_snapshot   jsonb NOT NULL CHECK (jsonb_typeof(seller_snapshot) = 'object'),
    customer_snapshot jsonb NOT NULL CHECK (jsonb_typeof(customer_snapshot) = 'object'),
    items_snapshot    jsonb NOT NULL CHECK (jsonb_typeof(items_snapshot) = 'array'),
    sale_date         timestamptz NOT NULL,
    sale_channel      varchar NOT NULL,
    total_amount      numeric NOT NULL CHECK (total_amount >= 0),
    invoice_status    varchar NOT NULL DEFAULT 'issued' CHECK (invoice_status IN ('issued', 'void')),
    issued_at         timestamptz NOT NULL DEFAULT now()
);
