## ER Diagram

```mermaid
erDiagram
  CUSTOMERS ||--o{ ACCOUNTS : "owns (1:N)"
  ACCOUNTS ||--o{ TRANSACTIONS : "initiates (1:N)"
  MERCHANTS |o--o{ TRANSACTIONS : "receives (1:N)"
  TRANSACTIONS ||--|{ LEDGER_ENTRIES : "produces (1:N)"
  ACCOUNTS ||--o{ LEDGER_ENTRIES : "affects (1:N)"
  CUSTOMERS {
    bigint customer_id PK
    text full_name
    text email UK
    date date_of_birth
    char country_code
    text risk_tier
    timestamptz created_at
    timestamptz updated_at
  }
  ACCOUNTS {
    bigint account_id PK
    bigint customer_id FK
    text account_type "checking, savings, credit, settlement"
    char currency
    text status
    timestamptz created_at
    timestamptz updated_at
  }
  MERCHANTS {
    bigint merchant_id PK
    text name
    text category_code
    char country_code
  }
  TRANSACTIONS {
    uuid transaction_id PK
    bigint account_id FK
    bigint merchant_id FK "nullable"
    numeric amount
    char currency
    text txn_type
    text status
    timestamptz created_at
  }
  LEDGER_ENTRIES {
    bigint entry_id PK
    uuid transaction_id FK
    bigint account_id FK
    text direction
    numeric amount
    timestamptz created_at
  }
```