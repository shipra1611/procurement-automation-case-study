# Engineering challenges

Design problems the platform has to solve, the approach taken and the principle behind it. Code references point to the independent demonstrations in this repository.

## 1. Heterogeneous ingestion

| | |
|---|---|
| **Problem** | POs arrive by portal, API, email, pipeline export and file, each with its own schema, schedule and identifiers. |
| **Why it is hard** | A single downstream contract has to survive changes at any source. |
| **Approach** | One landing area per channel, then normalisation into a common line shape (`PO_RAW` for Flow B), keeping the newest copy of each PO line. |
| **Principle** | Contain source-specific behaviour at the edge. See `po_ingestion.py`. |

## 2. Channel-specific price and tax semantics

| | |
|---|---|
| **Problem** | A source price may be tax-inclusive, pre-tax or a transfer price, while the order API expects a pre-tax unit cost. |
| **Why it is hard** | Rounding differs between parties and each channel needs its own derivation. |
| **Approach** | Explicit per-channel rules, with tax rates from the SKU mapper and defined rounding points. |
| **Principle** | Make the meaning of every money field explicit. See [fixed-point arithmetic](15-implementation-patterns.md#fixed-point-money-arithmetic). |

## 3. Temporal SKU mapping

| | |
|---|---|
| **Problem** | Channel codes, internal SKUs, margins and tax rates change over time. |
| **Why it is hard** | An old PO must be judged by the rules in force on its date. |
| **Approach** | Validity-dated mapping rows, preferred-row ranking, dated history snapshots with a completeness guard and explicit unmapped alerts. |
| **Principle** | Join reference data as of the business date. See `sql/02_priced_lines.sql`. |

## 4. Data-driven warehouse routing

| | |
|---|---|
| **Problem** | Zone and warehouse depend on channel-specific location and dispatch names. |
| **Why it is hard** | Names evolve, and an ambiguous match is worse than no match. |
| **Approach** | Lookup in mapping data, accepted only when a name resolves to exactly one zone. |
| **Principle** | Route from data and refuse ambiguity. |

## 5. Idempotent processing

| | |
|---|---|
| **Problem** | Scheduled jobs and email actions can run more than once. |
| **Why it is hard** | Jobs, people and an external API each repeat work independently. |
| **Approach** | One token per notified PO, an already-resolved guard, notification logs and counting distinct order IDs. |
| **Principle** | Choose the unit of idempotency deliberately. See `sql/06_approval_claim.sql` for a recommended stronger claim. |

## 6. API credential lifecycle

| | |
|---|---|
| **Problem** | Order API tokens are short-lived and used by several jobs. |
| **Why it is hard** | A token can expire between being read and being used. |
| **Approach** | A shared token cache whose stored expiry is clipped below the issued lifetime by a scheduled task. |
| **Principle** | Centralise credentials and renew early. |

## 7. Asynchronous order synchronisation

| | |
|---|---|
| **Problem** | Orders return on a schedule, repeat across fetches and can span several invoices. |
| **Why it is hard** | A missing row may mean "not yet synced", and invoice rows are not orders. |
| **Approach** | Treat the API-synced copy as the source of truth, keep the latest fetch per invoice and aggregate at order grain. |
| **Principle** | State the grain and the lag of every dataset. See `sql/04_order_reconciliation.sql`. |

## 8. Validation snapshot freshness

| | |
|---|---|
| **Problem** | The live view is expensive, while emails and approval pages need fast reads. |
| **Why it is hard** | Materialising results trades consistency for latency. |
| **Approach** | Frequent scheduled refresh, task-history checks, live-against-snapshot comparison and on-demand refresh. |
| **Principle** | Treat a snapshot as a cache with an observable age. |

## 9. External API integration

| | |
|---|---|
| **Problem** | Order creation and sync depend on authentication, remote availability and reference records held elsewhere. |
| **Why it is hard** | A response can be lost even when the remote action succeeded. |
| **Approach** | Shared authentication and independent processing of each PO in a batch. The demonstration adds look-up-before-retry. |
| **Principle** | Isolate failures and make re-execution safe. See `approval_workflow.py`. |

## 10. Customer and location resolution

| | |
|---|---|
| **Problem** | Sites can have several similar customer records, messy addresses or no history. |
| **Why it is hard** | A confident wrong answer is costlier than a held order. |
| **Approach** | Ordered evidence rules, explanations, holds, a leakage-free backtest and shadow operation. |
| **Principle** | Measure a replacement against real decisions before giving it authority. |
