# System Design Cheat Sheet — All 11 Lessons Mapped to Payment Helper

Based on Martin Kleppmann's *Designing Data-Intensive Applications* (DDIA), mapped directly to our live AWS `us-east-1` + Python + SQLite WAL + S3 + SNS + Razorpay architecture.

---

### Lesson 1: The Basic Diagram
```text
[Browser: web/] ──HTTPS──> [AWS Lambda: lambda_handler.py]
                               ├──> [SQLite B-Tree + WAL] (ACID ledger & triggers)
                               ├──> [Razorpay Test Mode API] (real order_... creation)
                               ├──> [Amazon S3] (append-only JSON audit bundles)
                               ├──> [Amazon SNS -> Gmail] (exact flagged ID alerts)
                               └──> [CloudWatch Logs] (structured JSON request logs)
```

### Lesson 2: Three Goals (Reliable, Scalable, Maintainable)
* **Reliable:** Two-Phase Outbox (`T1 -> external call -> T2`), idempotency keys (`idem_...`), and SQLite triggers forbidding `UPDATE`/`DELETE`.
* **Scalable:** Stateless AWS Lambda scales horizontally automatically.
* **Maintainable:** Clean modular `web/` (1 folder per page) + 11 focused Python files under `ledgerconnect/`.

### Lesson 3: Why Systems Break (Hardware, Software, People)
* **Hardware:** S3 audit bundles survive Lambda container restarts; S3 Bucket Versioning protects against accidental deletes.
* **Software (Race Conditions):** Per-mandate locks + `BEGIN IMMEDIATE` prevent two simultaneous clicks from double-closing the same payment (verified by `test_07_concurrent_acid_isolation`).
* **People (Config Errors):** `.policy-freeze` + `scripts/check_import_boundary.py` fail CI if anyone accidentally edits policy math or imports an LLM into the money path.

### Lesson 4: Ship Without Breaking Production
* **Staging vs Prod:** Publish Lambda Version (`v1`), create **`prod`** alias → `v1` and **`staging`** alias → `$LATEST`.
* **Fast Rollback:** Point `prod` alias back to the previous version in 1 click.
* **Monitoring:** Structured JSON logs emitted on every request in CloudWatch Logs + CloudWatch Alarm on `Errors > 0` wired to SNS Gmail.

### Lesson 5: Scale Out, Not Up
* **Level 1 (Current):** Single AWS Lambda Function URL + `/tmp` SQLite + S3 + SNS (`$0.00`).
* **Level 2 (Growth):** Add **DynamoDB / RDS Read Replicas** + API caching.
* **Level 3 (High Scale):** Add **Amazon SQS** background worker queue + shard ledger by `institution_id`.

### Lesson 6: SQL vs NoSQL ("Count the Joins")
* **SQL (SQLite / RDS MySQL):** Used for money, ledger rows, and ACID updates (`recon_ledger.py`) where exactness and transactions are mandatory.
* **NoSQL / Object Storage (S3):** Used for immutable batch audit snapshots (`audit-bundles/batch_*.json`).

### Lesson 7: Transactions (ACID)
* **Atomicity:** `BEGIN IMMEDIATE ... COMMIT` ensures ledger rows and sequence numbers never half-write.
* **Consistency:** Integer minor units (`paise`/`cents`) — floats, booleans, and negative amounts fail closed.
* **Isolation:** Per-mandate thread lock + `BEGIN IMMEDIATE` prevents concurrent double-closes.
* **Durability:** Write-Ahead Log (`PRAGMA journal_mode=WAL`) + S3 external archive.

### Lesson 8: Indexes (Read vs Write Trade-Off)
* Indexed on `(mandate_id, seq)`, `(trace_id, seq)`, `(case_id, seq)`, and **`rrn_utr`** for instant student UTR lookup.
* **Trade-off:** Faster `O(log N)` reads in exchange for extra disk space and slightly slower writes.

### Lesson 9: B-Tree vs LSM-Tree + Write-Ahead Log (WAL)
* **SQLite B-Tree + WAL** (`recon_ledger.py`): Fast predictable reads for lookups, crash-safe WAL recovery.
* **S3 Append-Only JSON Segments:** Write-once, never edited — mirrors the immutability model of an LSM-Tree.

### Lesson 10: Specialized Databases
* **Search:** Built-in TF-IDF inverted index (`inhouse_ai.py`) for Payment Assistant Q&A (scales to **OpenSearch** later).
* **Time-Series:** **CloudWatch Metrics** tracks Lambda invocations, duration, and errors over time.
* **Analytics:** S3 JSON bundles can be queried directly with **Amazon Athena** when data grows.

### Lesson 11: How Services Talk (Monolith First, Encoding, Async Queue)
* **Monolith First:** Clean modular monolith in 1 Lambda zip (`144 KB`) — easy to debug and deploy.
* **Precision Trap:** All money is stored as **integer paise/cents** (never JS/JSON floats).
* **Async Work:** Slow work (bank emails, audit archives) is cleanly separated via **AWS SNS** (and optional **SQS** queue for high volume).
