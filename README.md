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

Requires Docker Desktop and Python 3.10 or newer.

```bash
cp .env.example .env     # then set a real password in .env
make up                  # starts Postgres and waits until it is healthy

python3 -m venv .venv
source .venv/bin/activate
pip install -r ingestion/generator/requirements.txt

python ingestion/generator/generator.py --rate 5 --max-events 200
```

The first run seeds 500 customers, their accounts, and 50 merchants, then writes payments. When it finishes it checks the ledger and prints the number of transactions whose debits and credits differ. It exits with an error if that number is not zero.

Explore the data:

```bash
make psql
```
```sql
SELECT txn_type, count(*) FROM core.transactions GROUP BY 1;
SELECT pattern, count(*) FROM sim.fraud_labels GROUP BY 1 ORDER BY 2 DESC;
```

### Generator options

| Option | Default | Meaning |
|---|---|---|
| `--rate` | 5 | Payments per second |
| `--fraud-rate` | 0.02 | Chance that a time slot starts a fraud pattern |
| `--max-events` | 0 | Stop after this many payments. 0 runs until Ctrl+C. |
| `--seed` | 42 | Random seed, for repeatable populations and amounts |

### Fraud patterns

Each injected pattern is labeled in `sim.fraud_labels`, a separate schema so the labels never flow through change data capture.

| Pattern | What it simulates |
|---|---|
| `velocity_burst` | 6 to 10 small payments from one account within two minutes |
| `amount_outlier` | One payment 10 to 50 times the account's usual spend |
| `geo_mismatch` | Two payments in two different foreign countries within a minute |
| `card_testing` | A few tiny charges, then one large payment |
| `high_risk_category` | A payment at a betting or quasi-cash merchant |

### Tests and reset

```bash
python -m pytest tests   # needs pytest installed: pip install pytest
make reset               # deletes all data and volumes
```

## Roadmap

- [x] Phase 1: Repo, Docker, source schema, constraints
- [x] Phase 2: Transaction generator with injected fraud patterns
- [ ] Phase 3: CDC with Debezium into Kafka
- [ ] Phase 4: Streaming to Bronze (Iceberg on MinIO)
- [ ] Phase 5: dbt Silver and Gold (star schema, SCD2)
- [ ] Phase 6: Orchestration and data quality
- [ ] Phase 7: Dashboard, Terraform, CI/CD, docs

## Repository layout

| Path | Purpose |
|---|---|
| `sql/init/` | Core banking schema, fraud-label table, and CDC setup, run automatically on first boot |
| `ingestion/generator/` | Transaction generator: seeds the population and streams payments with labeled fraud patterns |
| `tests/` | Unit tests for the generator's payment and fraud-pattern logic |
| `docs/` | Design documents: schema, generator, and CDC |
| `docker-compose.yml` | Local services |
| `Makefile` | Shortcuts: `make up`, `make down`, `make psql`, `make reset` |