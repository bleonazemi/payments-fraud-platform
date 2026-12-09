CREATE SCHEMA IF NOT EXISTS sim;

CREATE TABLE sim.fraud_labels (
    transaction_id UUID PRIMARY KEY REFERENCES core.transactions(transaction_id),
    pattern        TEXT NOT NULL
                   CHECK (pattern IN ('velocity_burst', 'amount_outlier',
                                      'geo_mismatch', 'card_testing',
                                      'high_risk_category')),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);