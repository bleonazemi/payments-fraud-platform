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