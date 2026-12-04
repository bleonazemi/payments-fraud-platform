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

CREATE TABLE core.transactions (
    transaction_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id    BIGINT NOT NULL REFERENCES core.accounts(account_id),
    merchant_id   BIGINT REFERENCES core.merchants(merchant_id),
    amount        NUMERIC(14,2) NOT NULL
                  CHECK (amount > 0),
    currency      CHAR(3) NOT NULL,
    txn_type      TEXT NOT NULL
                  CHECK (txn_type IN ('PAYMENT', 'TRANSFER', 'CASH_OUT')),
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'completed', 'failed')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE core.ledger_entries (
    entry_id      BIGSERIAL PRIMARY KEY,
    transaction_id UUID NOT NULL REFERENCES core.transactions(transaction_id),
    account_id    BIGINT NOT NULL REFERENCES core.accounts(account_id),
    direction     TEXT NOT NULL CHECK (direction IN ('DEBIT', 'CREDIT')),
    amount        NUMERIC(14,2) NOT NULL 
                  CHECK (amount > 0),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_txn_account_time
    ON core.transactions (account_id, created_at DESC);

CREATE INDEX idx_ledger_transaction
    ON core.ledger_entries (transaction_id);

CREATE INDEX idx_ledger_account
    ON core.ledger_entries (account_id);

CREATE INDEX idx_accounts_customer
    ON core.accounts (customer_id);

