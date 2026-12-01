# Entity Relationships

- **customers 1:N accounts:** one customer can own many accounts, but each account belongs to exactly one customer. `accounts.customer_id` holds the link.
- **accounts 1:N transactions:** one account can initiate many transactions, but each transaction comes from one account. `transactions.account_id` holds the link.
- **merchants 1:N transactions:** one merchant can receive many transactions, but each transaction pays one merchant. `transactions.merchant_id` holds the link.
- **transactions 1:N ledger_entries:** one transaction produces one or more ledger entries, but each entry belongs to one transaction. `ledger_entries.transaction_id` holds the link.
- **accounts 1:N ledger_entries:** one account can appear in many ledger entries, but each entry hits one account. `ledger_entries.account_id` holds the link.

The foreign key always sits on the "many" side.