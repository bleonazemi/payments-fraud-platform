# CDC Design: Postgres to Kafka

**Status:** Draft. Property names and image tags below must be checked against the Debezium documentation for the version I pin.

## 1. Purpose

Every row the generator writes into the core banking database must reach the streaming layer as an ordered event, within about a second, without the generator or the database schema knowing a broker exists. Change data capture (CDC) does that by reading the database's own change log instead of querying tables.

The same stream feeds three later needs: real-time fraud rules in Phase 4, the Bronze layer of the lake, and the audit trail that lets every downstream record be traced to a source position.

## 2. Architecture

```
Postgres (core schema) -> WAL -> Debezium (in Kafka Connect) -> Redpanda topics -> [Phase 4: Spark]
```

- **Postgres to WAL:** every committed insert, update, and delete is already written to the write-ahead log.
- **WAL to Debezium:** with `wal_level=logical`, Postgres can decode the log into row-level changes. Debezium reads them through a replication slot using the `pgoutput` plugin.
- **Debezium to Redpanda:** Debezium runs inside Kafka Connect and publishes one event per row change to a topic per table.
- **Redpanda to Spark:** consumers read topics at their own pace and can replay from any retained offset.

**Broker choice:** Redpanda, which speaks the Kafka API but runs as a single lightweight process, because the development machine has 8 GB of RAM. Kafka Connect still runs on the JVM and is the heaviest container. The reasoning will be recorded in an architecture decision record.

## 3. Why CDC and not the alternatives

| Approach | What it misses or breaks |
|---|---|
| Polling on `updated_at` | Misses deletes (the row is gone, so there is nothing to query). Misses intermediate states when a row changes twice between polls. Needs an index and a reliable `updated_at` on every table. Adds query load to the source. Append-only tables such as the ledger have no `updated_at` to poll. |
| Dual writes (application writes to the database and the broker) | The two writes can't be made atomic, so a crash between them leaves the systems disagreeing. Every writer must remember to publish. Ordering across the two systems is not guaranteed. |
| Log-based CDC (Debezium) | Reads the committed log, so nothing is missed, deletes appear as events, order follows commit order, and the application is unchanged. The cost is operating a slot, a connector, and a broker. |

## 4. Postgres side

**`wal_level=logical`.** The default level (`replica`) records enough to rebuild physical copies of the database. `logical` adds the information needed to decode changes into rows (old and new values, subject to the replica identity), which is what a logical consumer like Debezium reads. It was set in Phase 1 in `docker-compose.yml`.

**Replication slot.** A slot is a server-side bookmark that records how far a consumer has read, and it forces Postgres to keep every WAL file the consumer has not yet confirmed.

- **If the consumer is down while Postgres keeps writing,** the retained WAL grows without limit and fills the disk. A full disk stops the database from accepting writes, so a stopped connector can take down the source system.
- **Detection:** query `pg_replication_slots` and compare the slot's position to the current WAL position with `pg_wal_lsn_diff`. Alert on lag in bytes.
- **Limit:** set `max_slot_wal_keep_size` so Postgres invalidates a slot that falls too far behind instead of filling the disk. The trade-off is that an invalidated slot needs a fresh snapshot.
- **Cleanup:** a slot whose connector was deleted keeps holding WAL until it is dropped with `pg_drop_replication_slot`.

**Dedicated role.** A role named for CDC with the `REPLICATION` attribute and `SELECT` on the captured tables (the initial snapshot reads them), instead of the superuser the container creates. It is created in `sql/init/03_cdc.sql`.

**Publication.** A publication names the tables whose changes are published. I create it explicitly, for the five `core` tables only, and tell Debezium not to manage it (`publication.autocreate.mode=disabled`). That makes the captured set a reviewed line of SQL instead of a connector default that could pick up every table in the database.

**Replica identity.**

| Setting | What an update or delete event carries in `before` | Use for |
|---|---|---|
| `DEFAULT` | Only the primary key (and for updates, only when it changed). Other columns are missing. | Append-only tables: `transactions`, `ledger_entries` |
| `FULL` | The entire old row | Tables whose rows change: `customers`, `accounts`, where SCD Type 2 history and audits want the old values |

## 5. What a change event looks like

| Field | Meaning |
|---|---|
| `before` | The row before the change. Null for inserts. For updates and deletes its content depends on the replica identity. |
| `after` | The row after the change. Null for deletes. |
| `op` | `c` create, `u` update, `d` delete, `r` read (a row captured by the initial snapshot), `t` truncate |
| `ts_ms` (top level) | When Debezium processed the event |
| `source.ts_ms` | When the change was committed in the database |
| `source.lsn`, `source.txId` | Position in the WAL and the transaction. These give every record a traceable origin and support deduplication. |

**Latency measurement:** `ts_ms` minus `source.ts_ms` is the capture delay, one component of end-to-end latency in Phase 4.

**Initial snapshot:** the generator seeds the population before the connector exists, so the first connector start snapshots existing rows as `op = r` events before streaming new changes. Row counts in topics therefore equal snapshot rows plus later changes.

**Type handling (money must stay exact):**
- `NUMERIC` defaults to a binary decimal encoding that is unreadable in JSON. Setting `decimal.handling.mode=string` keeps exact digits. Never `double`.
- `TIMESTAMPTZ` becomes an ISO-8601 string with time zone, and `UUID` becomes a string.

## 6. Kafka layer

- **Why a broker between Postgres and Spark:** consumers can be down without losing data, because events are retained and replayable. Several consumers (streaming rules, the lake writer, an audit sink) can read the same stream independently. Postgres never has to know who is listening.
- **Topic naming:** `<topic.prefix>.<schema>.<table>`. With prefix `bank`, the transactions table is `bank.core.transactions`.
- **Message key:** the row's primary key, which is Debezium's default. For transactions that is `transaction_id`. All changes to one row go to one partition in commit order.
- **Cross-table ordering is not guaranteed.** A transaction and its ledger entries are keyed differently (`entry_id` for entries), so they can land on different partitions and arrive in either order. The streaming job must tolerate that, using a join window and a watermark.
- **Partitions:** one per topic to start. A single partition gives total order and is far more throughput than the generator produces on a laptop. Raise it later only if measurement shows a need.
- **Delivery:** at-least-once. After a restart some events can repeat, so consumers deduplicate on the primary key and the LSN.
- **Serialization:** JSON with schemas disabled to begin with. Avro with a schema registry is the later step for formal data contracts (see open questions).

## 7. What is captured, and what is not

- **Captured:** `core.customers`, `core.accounts`, `core.merchants`, `core.transactions`, `core.ledger_entries`.
- **Not captured:** `sim.fraud_labels`. It holds the ground truth about which transactions are fraud. If it were published, the detection rules could read the answer and the precision and recall measured in Phase 4 would mean nothing. Keeping it out of the publication, and out of `table.include.list` as a second guard, keeps the evaluation honest.

## 8. Planned connector configuration

Illustrative, to be verified against the pinned Debezium version:

```json
{
  "name": "core-banking-connector",
  "config": {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "plugin.name": "pgoutput",
    "database.hostname": "postgres",
    "database.port": "5432",
    "database.dbname": "core_banking",
    "database.user": "<cdc role>",
    "database.password": "<from environment, never committed>",
    "topic.prefix": "bank",
    "schema.include.list": "core",
    "table.include.list": "core.customers,core.accounts,core.merchants,core.transactions,core.ledger_entries",
    "publication.name": "bank_publication",
    "publication.autocreate.mode": "disabled",
    "slot.name": "bank_slot",
    "snapshot.mode": "initial",
    "decimal.handling.mode": "string",
    "heartbeat.interval.ms": "10000"
  }
}
```

`heartbeat.interval.ms` lets the connector keep advancing the slot when no captured table changes but other activity moves the log forward, which stops idle periods from pinning WAL.

## 9. Failure modes

| Failure | What happens | Recovery |
|---|---|---|
| Kafka Connect or the connector stops | Nothing is lost. The slot retains WAL, and the connector resumes from its stored offset. WAL accumulates on disk meanwhile, and some events may repeat after restart. | Restart the connector, watch slot lag fall, and rely on consumer deduplication |
| Redpanda is down | The connector cannot publish and retries or fails. WAL accumulates as above. | Restore the broker, restart the connector if it failed |
| Postgres restarts | The slot survives restarts. The connector reconnects and continues. | Confirm the slot is active after startup |
| Connector deleted but slot remains | WAL accumulates indefinitely | Drop the slot with `pg_drop_replication_slot` |
| Postgres volume wiped but the connector's stored offsets survive in the broker | The connector tries to resume from a position that no longer exists | Reset everything together: `make reset` removes all compose volumes, so state stays consistent. If only one side is recreated, delete the connector and its topics before starting again. |
| Disk fills from WAL | The database stops accepting writes | Monitor slot lag, set `max_slot_wal_keep_size`, and drop abandoned slots |

## 10. How I will verify it

1. **Counts:** after a generator run, for each table, Postgres row count equals the topic's message count (snapshot reads plus later creates, with no deletes in play).
2. **Update and delete:** change a customer row and delete a test row, then check the `u` and `d` events and the content of `before` under each replica identity.
3. **Recovery:** stop the connector, run the generator, restart the connector, and confirm no rows are missing from the topics (and note any repeats).
4. **Slot lag:** run the lag query during that outage and confirm it rises, then falls after recovery.
5. **Latency:** compute `ts_ms - source.ts_ms` over a run and record the median and 95th percentile.
6. **Exclusion:** confirm no topic exists for `sim.fraud_labels`.

## 11. Open questions

1. How should the CDC role's password reach the init SQL without being hardcoded? SQL files cannot read environment variables, so this probably needs a small shell init script.
2. Should events use Avro with a schema registry from the start, so the schemas act as data contracts? Redpanda includes a registry. Starting with JSON is simpler, and the cost is migrating later.
3. Is one partition per topic still right once Phase 4 benchmarks run at higher rates?
4. Should the connector's offsets and topics be rebuilt automatically by `make reset`, or left to a separate target?