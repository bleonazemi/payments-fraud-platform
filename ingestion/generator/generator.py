import os
import random
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from faker import Faker

from decimal import Decimal
import uuid

from dataclasses import dataclass

from collections import defaultdict

import time

import argparse

from typing import Optional

import math

import heapq

import sys


COUNTRIES = ["US", "GB", "CA", "DE", "MX", "FR", "AU"]
COUNTRY_WEIGHTS = [70, 8, 6, 5, 4, 4, 3]
MERCHANT_COUNTRY_WEIGHTS = [85, 3, 3, 3, 3, 2, 1]
RISK_TIERS = ["low", "medium", "high"]
RISK_WEIGHTS = [80, 15, 5]
NORMAL_CATEGORIES = ["5411", "5812", "5541", "5999", "5311", "4121", "5912", "5732"]
HIGH_RISK_CATEGORIES = ["7995", "6051"]

AMOUNT_MU = 3.4
AMOUNT_SIGMA = 1.0
MIN_AMOUNT = 0.50
MAX_AMOUNT = 5000.00

HIGH_RISK_CATEGORIES = ["7995", "6051"]

TXN_TYPES = ["PAYMENT", "TRANSFER", "CASH_OUT"]
TXN_TYPE_WEIGHTS = [80, 15, 5]

AMOUNT_MU_SPREAD = 0.4
MAX_OUTLIER_AMOUNT = 50000.00

RECONCILE_SQL = """
SELECT transaction_id
FROM core.ledger_entries
GROUP BY transaction_id
HAVING SUM(CASE WHEN direction = 'CREDIT' THEN amount ELSE -amount END) <> 0
"""


def connect():
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    return psycopg.connect(
        host="localhost",
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        autocommit=True,
    )


def seed(conn, rng, fake, n_customers):
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM core.customers")
        if cur.fetchone()[0] > 0:
            print("Data already exists, skipping seed.")
            return
        
        cur.execute(
            "INSERT INTO core.customers (full_name, email, country_code) "
            "VALUES ('Platform Settlement', 'platform@example.com', 'US') "
            "RETURNING customer_id"
        )
        platform_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO core.accounts (customer_id, account_type, currency) "
            "VALUES (%s, 'settlement', 'USD')",
            (platform_id,),
        )

        for i in range(n_customers):
            cur.execute(
                "INSERT INTO core.customers "
                "(full_name, email, date_of_birth, country_code, risk_tier) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING customer_id",
                (
                    fake.name(),
                    f"{i}.{fake.email()}",
                    fake.date_of_birth(minimum_age=18, maximum_age=85),
                    rng.choices(COUNTRIES, COUNTRY_WEIGHTS)[0],
                    rng.choices(RISK_TIERS, RISK_WEIGHTS)[0],
                ),
            )
            customer_id = cur.fetchone()[0]

            cur.execute(
                "INSERT INTO core.accounts (customer_id, account_type, currency) "
                "VALUES (%s, 'checking', 'USD')",
                (customer_id,),
            )
            if rng.random() < 0.30:
                cur.execute(
                    "INSERT INTO core.accounts (customer_id, account_type, currency) "
                    "VALUES (%s, 'savings', 'USD')",
                    (customer_id,),
                )

    print(f"Seeded {n_customers} customers plus the platform customer.")


def seed_merchants(conn, rng, fake, n_merchants):
    n_merchants = max(n_merchants, 20)
    n_risky = max(2, n_merchants // 10)

    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM core.merchants")
        if cur.fetchone()[0] > 0:
            print("Merchants already exists, skipping seed.")
            return
                
        for i in range(n_merchants):
            if len(COUNTRIES) <= i < len(COUNTRIES) + n_risky:
                category = HIGH_RISK_CATEGORIES[i % len(HIGH_RISK_CATEGORIES)]
            else:
                category = rng.choice(NORMAL_CATEGORIES)

            if i < len(COUNTRIES):
                country = COUNTRIES[i]
            else:
                country = rng.choices(COUNTRIES, MERCHANT_COUNTRY_WEIGHTS)[0]

                
            cur.execute(
                "INSERT INTO core.merchants (name, category_code, country_code) "
                "VALUES (%s, %s, %s)",
                (fake.company(), category, country),
            )
    
    print(f"Seeded {n_merchants} merchants ({n_risky} high-risk).")


def get_settlement_account(conn):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT account_id FROM core.accounts "
            "WHERE account_type = 'settlement' ORDER BY account_id LIMIT 1"
        )
        return cur.fetchone()[0]


@dataclass(frozen=True)
class Account:
    account_id: int
    customer_id: int
    country: str
    mu: float


@dataclass(frozen=True)
class Merchant:
    merchant_id: int
    country: str
    category: str


@dataclass(frozen=True)
class Payment:
    account: Account
    amount: Decimal
    txn_type: str
    merchant: Optional[Merchant]
    credit_account_id: int
    pattern: Optional[str] = None


def account_mu(seed, account_id):
    return random.Random(f"{seed}:{account_id}").gauss(AMOUNT_MU, AMOUNT_MU_SPREAD)


def load_state(conn, seed):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT a.account_id, a.customer_id, c.country_code "
            "FROM core.accounts a "
            "JOIN core.customers c ON c.customer_id = a.customer_id "
            "WHERE a.account_type <> 'settlement' AND a.status = 'active' "
            "ORDER BY a.account_id"
        )
        accounts = [Account(r[0], r[1], r[2], account_mu(seed, r[0])) for r in cur.fetchall()]

        cur.execute(
            "SELECT merchant_id, country_code, category_code "
            "FROM core.merchants ORDER BY merchant_id"
        )
        merchants = [Merchant(r[0], r[1], r[2]) for r in cur.fetchall()]

    return accounts, merchants, get_settlement_account(conn)


def money(value):
    """Exact 2-decimal money. Never pass floats to a NUMERIC column."""
    return Decimal(f"{value:.2f}")


def normal_amount(rng, mu):
    raw = rng.lognormvariate(mu, AMOUNT_SIGMA)
    return money(min(max(raw, MIN_AMOUNT), MAX_AMOUNT))


def group_merchants(merchants):
    """Normal merchants grouped by country, plus a flat list of all normal ones."""
    by_country = defaultdict(list)
    normal = []
    for m in merchants:
        if m.category not in HIGH_RISK_CATEGORIES:
            by_country[m.country].append(m)
            normal.append(m)
    return by_country, normal


def pick_merchant(rng, country, by_country, normal):
    domestic = by_country.get(country)
    if domestic and rng.random() < 0.95:
        return rng.choice(domestic)
    return rng.choice(normal)


def pick_other_account(rng, accounts, account):
    while True:
        other = rng.choice(accounts)
        if other.customer_id != account.customer_id:
            return other    


def normal_payment(rng, accounts, by_country, normal, settlement_id):
    account = rng.choice(accounts)
    txn_type = rng.choices(TXN_TYPES, TXN_TYPE_WEIGHTS)[0]
    amount = normal_amount(rng, account.mu)

    if txn_type == "PAYMENT":
        merchant = pick_merchant(rng, account.country, by_country, normal)
        credit_account_id = settlement_id
    elif txn_type == "TRANSFER":
        merchant = None
        credit_account_id = pick_other_account(rng, accounts, account).account_id
    else:
        merchant = None
        credit_account_id = settlement_id

    return Payment(account, amount, txn_type, merchant, credit_account_id)


def plan_high_risk(rng, accounts, risky_merchants, settlement_id):
    account = rng.choice(accounts)
    merchant = rng.choice(risky_merchants)
    amount = money(rng.uniform(20,400))
    payment = Payment(account, amount, "PAYMENT", merchant, settlement_id, "high_risk_category")

    return[(0.0, payment)]


def plan_amount_outlier(rng, accounts, by_country, normal, settlement_id):
    account = rng.choice(accounts)
    typical = math.exp(account.mu)          # median spend for this account
    amount = money(min(typical * rng.uniform(10, 50), MAX_OUTLIER_AMOUNT))
    merchant = pick_merchant(rng, account.country, by_country, normal)
    payment = Payment(account, amount, "PAYMENT", merchant, settlement_id, "amount_outlier")
    return [(0.0, payment)]


def plan_velocity_burst(rng, accounts, by_country, normal, settlement_id):
    account = rng.choice(accounts)
    plan = []
    t = 0.0
    for _ in range(rng.randint(6, 10)):
        merchant = pick_merchant(rng, account.country, by_country, normal)
        amount = money(rng.uniform(5, 40))
        payment = Payment(account, amount, "PAYMENT", merchant,
                          settlement_id, "velocity_burst")
        plan.append((t, payment))
        t += rng.uniform(4, 11)
    return plan


def plan_geo_mismatch(rng, accounts, by_country, settlement_id ):
    account = rng.choice(accounts)
    foreign = [c for c in by_country if c != account.country]
    c1, c2 = rng.sample(foreign, 2)
    first = Payment(account, money(rng.uniform(20, 200)), "PAYMENT", 
                    rng.choice(by_country[c1]), settlement_id, "geo_mismatch")
    second = Payment(account, money(rng.uniform(20, 200)), "PAYMENT", 
                     rng.choice(by_country[c2]), settlement_id, "geo_mismatch")
    return [(0.0, first), (rng.uniform(20, 60), second)]


def plan_card_testing(rng, accounts, by_country, normal, settlement_id):
    account = rng.choice(accounts)
    merchant = pick_merchant(rng, account.country, by_country, normal)
    plan = []
    t = 0.0
    for _ in range(rng.randint(3, 5)):
        amount = money(rng.uniform(0.50, 2.00))
        probe = Payment(account, amount, "PAYMENT", merchant,
                        settlement_id, "card_testing")
        plan.append((t, probe))
        t += rng.uniform(5, 20)

    t += rng.uniform(10, 30)

    amount = money(rng.uniform(200, 1500))
    big = Payment(account, amount, "PAYMENT", merchant,
                        settlement_id, "card_testing")
    plan.append((t, big))

    return plan


def reconcile(conn):
    """Number of transactions whose debits do not equal credits."""
    with conn.cursor() as cur:
        cur.execute(RECONCILE_SQL)
        return len(cur.fetchall())


def start_fraud(rng, accounts, by_country, normal, risky, settlement_id):
    pattern = rng.choices(
        ["velocity_burst", "amount_outlier", "geo_mismatch", "card_testing", "high_risk_category"],
        [30, 25, 20, 15, 10],
    )[0]
    if pattern == "velocity_burst":
        return plan_velocity_burst(rng, accounts, by_country, normal, settlement_id)
    elif pattern == "amount_outlier":
        return plan_amount_outlier(rng, accounts, by_country, normal, settlement_id)
    elif pattern == "geo_mismatch":
        return plan_geo_mismatch(rng, accounts, by_country, settlement_id)
    elif pattern == "card_testing":
        return plan_card_testing(rng, accounts, by_country, normal, settlement_id)
    else:
        return plan_high_risk(rng, accounts, normal, settlement_id)


def run(conn, rng, accounts, by_country, normal, risky, settlement_id, rate, fraud_rate, max_events):
    interval = 1.0 / rate
    next_slot = time.monotonic()
    queue = []
    count = 0
    seq = 0
    count = 0

    def write(p):
        write_payment(
            conn,
            account_id=p.account.account_id,
            credit_account_id=p.credit_account_id,
            merchant_id=p.merchant.merchant_id if p.merchant else None,
            amount=p.amount,
            txn_type=p.txn_type,
            pattern=p.pattern,
        )

    while max_events == 0 or count < max_events:
        wait = next_slot - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        next_slot = max(next_slot + interval, time.monotonic())
        now = time.monotonic()

        if queue and queue[0][0] <= now:
            p = heapq.heappop(queue)[2]
        elif rng.random() < fraud_rate:
            plan = start_fraud(rng, accounts, by_country, normal, risky, settlement_id)
            p = plan[0][1]
            for delay, later in plan[1:]:
                heapq.heappush(queue, (now + delay, seq, later))
                seq += 1        
        else:
            p = normal_payment(rng, accounts, by_country, normal, settlement_id)

        write(p)
        count += 1

    while queue:
        due, _, p = heapq.heappop(queue)
        wait = due - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        write(p)
        count += 1

    return count


def parse_args():
    p = argparse.ArgumentParser(description="Core banking transaction generator")
    p.add_argument("--rate", type=float, default=5.0, help="payments per second")
    p.add_argument("--max-events", type=int, default=0, help="maximum number of events to generate (0 for unlimited)")
    p.add_argument("--seed", type=int, default=42, help="random seed for reproducibility")
    p.add_argument("--fraud-rate", type=float, default=0.02, help="chance that a slot starts a fraud pattern")
    
    return p.parse_args()


def write_payment(conn, account_id, credit_account_id, merchant_id, amount, txn_type, pattern=None):
    txn_id = uuid.uuid4()
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "INSERT INTO core.transactions (transaction_id, account_id, merchant_id, amount, currency, txn_type, status) "
            "VALUES (%s, %s, %s, %s, 'USD', %s, 'completed')",
            (txn_id, account_id, merchant_id, amount, txn_type),
        )

        cur.execute(
            "INSERT INTO core.ledger_entries (transaction_id, account_id, direction, amount) "
            "VALUES (%s, %s, 'DEBIT', %s)",
            (txn_id, account_id, amount),
        )

        cur.execute(
            "INSERT INTO core.ledger_entries (transaction_id, account_id, direction, amount) "
            "VALUES (%s, %s, 'CREDIT', %s)",
            (txn_id, credit_account_id, amount),        
            )

        if pattern:
            cur.execute(
                "INSERT INTO sim.fraud_labels (transaction_id, pattern) VALUES (%s, %s)",
                (txn_id, pattern),
            )

    return txn_id

    
def main():
    args = parse_args()
    rng = random.Random(args.seed)
    fake = Faker()
    fake.seed_instance(args.seed)

    conn = connect()
    seed(conn, rng, fake, n_customers=500)
    seed_merchants(conn, rng, fake, n_merchants=50)

    accounts, merchants, settlement_id = load_state(conn, args.seed)
    by_country, normal = group_merchants(merchants)


    
    risky = [m for m in merchants if m.category in HIGH_RISK_CATEGORIES]

    count = run(conn, rng, accounts, by_country, normal, risky, settlement_id,
                args.rate, args.fraud_rate, args.max_events)   

    bad = reconcile(conn)
    if bad:
        print("Reconciliation failed:", bad, "imbalanced transactions", file=sys.stderr)
        sys.exit(1)
    print("Reconciliation passed (0 imbalanced transactions).")
     
    
    print(f"Wrote {count} payments")

    conn.close()

if __name__ == "__main__":
    main()
