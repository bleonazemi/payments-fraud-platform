# Transaction Generator Design

## 1. Purpose

The generator simulates a payments company's customers. It seeds a population of customers, accounts, and merchants into the core banking database, then streams realistic payments into it at a controllable rate, with a share of injected fraud patterns.

The pipeline needs it for three reasons: Debezium needs a steady flow of row changes to capture, the streaming job needs known fraud patterns to detect, and every downstream layer needs data whose ground truth is known so correctness can be measured.

## 2. Fraud signals

| # | Signal | Why it looks suspicious | How the generator injects it |
|---|---|---|---|
| 1 | Velocity burst | Stolen cards get used fast, before they are blocked | One account makes 6 to 10 small payments ($5 to $40), 4 to 11 seconds apart, so always within 2 minutes |
| 2 | Amount outlier | Spending far above an account's normal behavior | One payment 10x to 50x the account's typical amount |
| 3 | Geographic mismatch | A card used in two countries far from its owner and from each other | Two payments at merchants in two different foreign countries, 20 to 60 seconds apart |
| 4 | Card testing | Fraudsters probe a card with tiny charges, then go big | 3 to 5 payments between $0.50 and $2.00, then one payment of $200 to $1,500, all within 5 minutes |
| 5 | High-risk category | Gambling and quasi-cash merchants carry elevated risk | One payment at a merchant with category `7995` (betting) or `6051` (quasi-cash) |

**Version 1 limitation:** time of day is not simulated. Every payment is stamped with the current time, so "odd hours" is not a signal yet. It can be added alongside the late-arriving data work in Phase 4.

**Which detection is which** (this decides the Phase 4 design):
- **Windowed rules:** velocity burst (count per account per 2 minutes) and card testing (small payments followed by a large one).
- **Stateful, needs per-account history:** amount outlier (compare to the account's typical amount) and geographic mismatch (remember the last country seen).
- **Simple row filter:** high-risk category.

**Ground truth.** The generator records which transactions it made fraudulent, so detection quality can be measured later. The labels do **not** go in `core.transactions`: a column like `is_fraud` would flow through CDC and let the pipeline cheat. Labels go in a separate schema (see section 7).

## 3. Amount realism

- **Why uniform amounts look fake:** a uniform draw from $1 to $1,000 makes a $900 purchase as likely as a $9 one. Real spending is mostly small purchases with a long tail of rare large ones, and a uniform generator would give a fraud model nothing realistic to contrast against.
- **Distribution:** log-normal. Its values are always positive, it is right-skewed, and it has a long tail, which is the shape of consumer spending.
- **Parameters:** `mu = 3.4`, `sigma = 1.0`. The median is about $30 (`e^3.4`), and roughly 1 payment in 100 exceeds $300. Amounts are rounded to 2 decimals, with a floor of $0.50 and a cap of $5,000.
- **Per-account variation:** each account gets its own `mu`, drawn around 3.4 with a spread of 0.4, so some accounts spend more than others. It is derived from the run's seed and the account ID, so it is reproducible and needs no extra database column. That variation is what makes "10x this account's normal" meaningful for the outlier signal.
- **Fraud amounts:** card-testing probes are $0.50 to $2.00. Outliers are 10x to 50x the account's typical amount, capped at $50,000. Burst payments stay small ($5 to $40) so they hide in volume.

## 4. Writing one payment safely

**Rows written per payment:** 1 row in `core.transactions` and 2 rows in `core.ledger_entries` (one DEBIT, one CREDIT). Fraud payments also get 1 row in `sim.fraud_labels`.

**Order of writes:**
1. Insert the transaction row. The ledger rows reference it by foreign key, so it must exist first.
2. Insert the DEBIT and CREDIT entries.
3. Insert the fraud label, if any.

**Failure scenario without protection:** if the program crashes after step 1, the database holds a transaction with no ledger entries. If a debit is written without its credit, money has vanished. The reconciliation query would flag either, but the bad rows would already exist, and CDC would already have shipped them downstream.

**Protection:** all inserts for one payment run inside one database transaction (`BEGIN ... COMMIT`). If anything fails, `ROLLBACK` undoes every insert, so a payment either exists completely or not at all. In psycopg 3, `with conn.transaction():` does this and rolls back automatically on an exception.

**Who gets debited and credited:**

| `txn_type` | Debit | Credit | `merchant_id` |
|---|---|---|---|
| PAYMENT | customer account | settlement account | set |
| TRANSFER | customer account | another customer's account | NULL |
| CASH_OUT | customer account | settlement account | NULL |

Normal traffic is 80% PAYMENT, 15% TRANSFER, and 5% CASH_OUT. A transfer never goes to the same customer who sent it.

**Settlement account lookup:** at startup, the generator queries for the account with `account_type = 'settlement'` and keeps its ID in memory. It does this once, not per payment.

**Normal spending is mostly domestic:** 95% of merchant payments go to a merchant in the customer's own country, so a foreign payment is rare in normal traffic and meaningful in fraud traffic.

**Not modeled:** account balances. The source schema has no balance column and does not block overdrafts, so the generator will not reject a payment for insufficient funds.

## 5. Controls

| Setting | Meaning | Default |
|---|---|---|
| `--rate` | Payments per second | 5 |
| `--fraud-rate` | Chance that a time slot starts a fraud pattern | 0.02 |
| `--customers` | Customers to seed | 500 |
| `--merchants` | Merchants to seed (minimum 20) | 50 |
| `--max-events` | Stop after this many payments (0 means run forever) | 0 |
| `--seed` | Random seed | 42 |
| `--seed-only` | Seed the population, then exit | off |

**Fraud rate is per slot, not per payment.** A single pattern spans several payments, so the share of fraud-labeled transactions is higher than `--fraud-rate`. The run summary prints the actual labeled count.

**Why a seed matters:** with a fixed seed, the same run produces the same customers, amounts, and fraud placements. A failing test can be reproduced exactly, and benchmark numbers compare like with like. All randomness comes from one seeded generator object (including the UUIDs), never from global calls.

**Rate control:** the loop schedules each slot against a monotonic clock, not a fixed sleep after each insert, so insert time does not slowly lower the real rate. It never tries to catch up after falling behind. Fraud follow-up payments wait in a time-ordered queue and are emitted when due, so a pattern's spacing is realistic without blocking normal traffic.

**Shutdown:** when `--max-events` is reached, any queued fraud follow-ups are written immediately so no pattern is left half-finished. The total can therefore exceed `--max-events`. Stopping with Ctrl+C drops the queue, so the last pattern may be incomplete.

**Credentials:** connection settings come from environment variables (the same `POSTGRES_*` names as `.env`), with host `localhost`. No credentials appear in source code.

## 6. Seed data

- **Customers:** 500 by default, with names and emails from Faker (seeded). Countries are weighted: 70% US, with the rest spread across GB, CA, DE, MX, FR, and AU. Risk tiers are 80% low, 15% medium, and 5% high. Birth dates make everyone 18 to 85.
- **Accounts:** every customer gets a checking account, and about 30% also get savings. All in USD.
- **Merchants:** 50 by default. The first seven cover every customer country, so each customer has a domestic merchant. The rest are about 85% US. At least 10% have high-risk categories (`7995` and `6051`), and the others use normal categories such as grocery 5411, restaurants 5812, and fuel 5541.
- **Platform row:** one customer, "Platform Settlement" (`platform@example.com`), owns one account with type `settlement`. This keeps `accounts.customer_id` NOT NULL.
- **Idempotent seeding:** the seed step skips entirely if customers already exist, so rerunning the generator does not duplicate the population. To start over, reset the database.

## 7. Ground-truth labels

Fraud labels live outside the `core` schema, so they never appear in CDC output from core tables:

```sql
CREATE SCHEMA IF NOT EXISTS sim;

CREATE TABLE sim.fraud_labels (
    transaction_id UUID PRIMARY KEY REFERENCES core.transactions(transaction_id),
    pattern        TEXT NOT NULL
                   CHECK (pattern IN ('velocity_burst', 'amount_outlier',
                                      'geo_mismatch', 'card_testing',
                                      'high_risk_category')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

This goes in its own init file, `sql/init/02_sim.sql`, which runs after the core schema. In Phase 4, joining detections against this table gives precision and recall for the fraud rules.

## 8. Open questions

1. Should the generator ever write timestamps in the past, to simulate late-arriving data and odd-hours fraud for the watermark work in Phase 4? Probably yes, but not in the first version.
2. How should duplicate delivery be tested? A duplicate `transaction_id` is rejected by the primary key, so duplicates would have to be injected downstream at the Kafka level, not in Postgres.
3. Is the settlement-account model enough, or should a periodic payout job later debit settlement and credit merchants?