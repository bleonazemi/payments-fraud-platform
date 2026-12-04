CREATE SCHEMA IF NOT EXISTS core;

CREATE TABLE core.customers (
    customer_id   BIGSERIAL PRIMARY KEY,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    date_of_birth DATE,
    country_code  CHAR(2) NOT NULL,
    risk_tier     TEXT NOT NULL DEFAULT 'low'
                  CHECK (risk_tier IN ('low', 'medium', 'high')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE core.merchants (
    merchant_id   BIGSERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    category_code TEXT NOT NULL,
    country_code  CHAR(2) NOT NULL
);

CREATE TABLE core.accounts (
    account_id    BIGSERIAL PRIMARY KEY,
    customer_id   BIGINT NOT NULL REFERENCES core.customers(customer_id),
    account_type  TEXT NOT NULL
                  CHECK (account_type IN ('checking', 'savings', 'credit', 'settlement')),
    currency      CHAR(3) NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active', 'frozen', 'closed')),   
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);