#!/bin/bash
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
     -v cdc_password="$CDC_PASSWORD" \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'EOSQL'

CREATE ROLE cdc WITH REPLICATION LOGIN PASSWORD :'cdc_password';

GRANT USAGE ON SCHEMA core TO cdc;
GRANT SELECT ON ALL TABLES IN SCHEMA core TO cdc;

CREATE PUBLICATION bank_publication FOR TABLE 
    core.customers,
    core.accounts,
    core.merchants,
    core.transactions,
    core.ledger_entries;

ALTER TABLE core.customers REPLICA IDENTITY FULL;
ALTER TABLE core.accounts  REPLICA IDENTITY FULL;

EOSQL