# Real-Time Payments & Fraud Analytics Platform

An end-to-end data engineering project that simulates a payments company: transactions are generated in a core banking database, streamed out with change data capture, processed in real time, modeled into a warehouse, and checked for fraud signals and ledger integrity.

> **Status:** Phase 1 complete (source database). Phase 2 complete (transaction generator). Building Phase 3 (change data capture).

## Target architecture

Postgres (OLTP) → Debezium CDC → Kafka/Redpanda → Spark Structured Streaming → Iceberg on MinIO → dbt → dashboard, orchestrated with Airflow, validated with Great Expectations, provisioned with Terraform. Everything runs locally in Docker with free tools.

## What exists so far

- Dockerized Postgres 16 with `wal_level=logical`, ready for Debezium
- A normalized core banking schema: customers, accounts, merchants, transactions, ledger entries
- A double-entry ledger: amounts are always positive, and a `DEBIT`/`CREDIT` direction column says which way money moves
- Exact money handling with `NUMERIC(14,2)`
- Constraints tested against bad data (negative amounts, invalid directions, orphaned foreign keys)
- A reconciliation query that finds transactions where debits do not equal credits

See [`docs/schema-design.md`](docs/schema-design.md) for the ER diagram and design decisions.

## Quick start

Requires Docker Desktop.

```bash
cp .env.example .env     # then set a real password in .env
make up                  # starts Postgres and waits until it is healthy
make psql                # opens a SQL shell
```

Inside `psql`, run `\dt core.*` to see the five tables.

## Roadmap

- [x] Phase 1: Repo, Docker, source schema, constraints
- [x] Phase 2: Transaction generator with injected fraud patterns
- [ ] Phase 3: CDC with Debezium into Kafka
- [ ] Phase 4: Streaming to Bronze (Iceberg on MinIO)
- [ ] Phase 5: dbt Silver and Gold (star schema, SCD2)
- [ ] Phase 6: Orchestration and data quality
- [ ] Phase 7: Dashboard, Terraform, CI/CD, docs

## Repository layout

| Folder | Purpose |
|---|---|
| `sql/init/` | Database schema, run automatically on first boot |
| `docs/` | Design documents and decision records |
| `docker-compose.yml` | Local services |