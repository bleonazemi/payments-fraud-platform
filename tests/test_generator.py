import math
import random
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingestion" / "generator"))
import generator as g

COUNTRIES = ["US", "GB", "CA", "DE", "MX", "FR", "AU"]


def make_world(seed=42):
    """A small fake population: no database needed."""
    rng = random.Random(seed)
    accounts = [
        g.Account(i, i, COUNTRIES[i % 7], g.account_mu(seed, i))
        for i in range(1, 41)
    ]
    merchants = [
        g.Merchant(i, COUNTRIES[i % 7], "7995" if i <= 2 else "5411")
        for i in range(1, 31)
    ]
    by_country, normal = g.group_merchants(merchants)
    risky = [m for m in merchants if m.category in g.HIGH_RISK_CATEGORIES]
    return rng, accounts, by_country, normal, risky, 999


def test_velocity_burst_shape():
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    for _ in range(50):
        plan = g.plan_velocity_burst(rng, accounts, by_country, normal, settlement_id)
        assert 6 <= len(plan) <= 10
        assert len({p.account.account_id for _, p in plan}) == 1   
        assert plan[-1][0] < 100    
        
        
def test_card_testing_shape():
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    for _ in range(50):
        plan = g.plan_card_testing(rng, accounts, by_country, normal, settlement_id)
        assert 4 <= len(plan) <= 6
        assert all(p.amount <= Decimal("2.00") for _, p in plan[:-1])
        assert plan[-1][1].amount >= Decimal("200")

    
def test_geo_mismatch_shape():
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    for _ in range(50):
        plan = g.plan_geo_mismatch(rng, accounts, by_country, settlement_id)
        assert len(plan) == 2
        p1 = plan[0][1]
        p2 = plan[1][1]
        assert p1.merchant.country != p2.merchant.country
        assert p1.merchant.country != p1.account.country
        assert p2.merchant.country != p1.account.country


def test_high_risk_shape():
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    for _ in range(50):
        plan = g.plan_high_risk(rng, accounts, risky, settlement_id)
        p = plan[0][1]
        assert p.merchant.category in g.HIGH_RISK_CATEGORIES


def test_amount_outlier_shape():
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    for _ in range(50):
        plan = g.plan_amount_outlier(rng, accounts, by_country, normal, settlement_id)
        p = plan[0][1]
        assert float(p.amount) >= 9.9 * math.exp(p.account.mu)


def test_valid_pattern_names_shape():          
    valid = {"velocity_burst", "card_testing", "geo_mismatch", "amount_outlier", "high_risk_category"}
    rng, accounts, by_country, normal, risky, settlement_id = make_world()
    seen = set()
    for _ in range(50):
        plan = g.start_fraud(rng, accounts, by_country, normal, risky, settlement_id)
        seen.update({p.pattern for _, p in plan})
    assert seen.issubset(valid)