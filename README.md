# Procurement Automation Case Study

An engineering case study of a production purchase-order automation platform: multi-channel ingestion, SQL validation in Snowflake, human-approved API order creation and scheduled operations on Google Cloud.

> **Independent, sanitised write-up.** Documentation, diagrams and code here were written for this portfolio. All sample data is fictional. This is not the production software. System status is a historical snapshot dated **23 November 2026**.

## Overview

Purchase orders (POs) from quick-commerce and marketplace channels are brought into Snowflake, validated against reference data and routed to an operations team. For marketplace and amended POs, a person confirms a decision and the system creates the order in EasyEcom, the order-management system. I worked on building and operating this automation.

| At a glance | |
|---|---|
| Scope | Eleven procurement channels |
| Flow A | Quick commerce; compares and alerts; original POs punched by hand |
| Flow B | Marketplaces; validate, approve, punch by API; live for six channel programmes |
| Amended POs | Versioned revisions, re-validated and approved |
| Customer Master | Python resolver running in **shadow mode** |
| Core stack | Python, SQL, Snowflake, Cloud Run, Cloud Scheduler, EasyEcom API |

## Business problem

Every channel delivers POs differently, prices mean different things from one source to the next, and an order is only safe to create once SKU, price, tax, value, warehouse and customer all check out. People need to see exceptions with reasons, act once, and know afterwards what was really punched. More in [Business problem](docs/02-business-problem.md).

## Key capabilities

- Per-channel ingestion from portals, APIs, email and files.
- A unified PO line model (`PO_RAW`) for marketplace channels.
- Validation of SKU mapping, MRP, margin-based price, PO tolerance, tax registration, minimum order value and warehouse routing, with `PASS`, `FAIL` and `NOT_CHECKED` outcomes.
- Token-based Punch and Reject links with a confirmation step.
- API order creation, scheduled order sync and punch alerts.
- Expected-versus-punched reconciliation for hand-punched channels.
- Operational Tracking through a dashboard, tracking sheet, logs and runbooks.

## Architecture

Dashed grey nodes are external services or third-party-managed components.

```mermaid
flowchart TB
    accTitle: Overall platform architecture
    accDescr: Purchase orders move from external sources through ingestion, processing, validation, notification, approval, order execution, fulfilment and analytics.

    SRC["PO sources<br/>portals, APIs, email, files"]:::external

    subgraph ING["1. Ingestion"]
        COL["Python collectors<br/>scheduled cloud jobs"]
        PIPE["Managed data pipeline<br/>and mailbox scripts"]:::external
    end

    subgraph DATA["2. Data processing in Snowflake"]
        LAND[("Landing tables")]
        RAW["Flow B: PO_RAW<br/>unified PO lines"]
        EXP["Flow A: checks on synced order data,<br/>expected vs punched lines"]
        REF[("Reference data<br/>SKU, product, zone, customer")]
    end

    subgraph VAL["3. Validation"]
        ENGINE["Validation Engine<br/>SQL views"]
        SNAP[("Validation snapshots")]
    end

    NOTIFY["4. Notification jobs"]
    OPS(["Operations team"]):::human
    APPROVE["5. Approval service<br/>Flow B and amended POs"]
    EE["6. Order execution<br/>EasyEcom API"]:::external
    FUL["7. Fulfilment<br/>warehouses"]:::external
    TRACK["8. Operational Tracking<br/>and analytics"]

    CMS["Customer Master resolver<br/>shadow mode"]
    SHADOW[("Shadow results<br/>not read by live flows")]

    SRC --> COL --> LAND
    SRC --> PIPE --> LAND
    PIPE --> REF
    LAND --> RAW --> ENGINE
    LAND --> EXP --> NOTIFY
    REF --> ENGINE
    ENGINE --> SNAP --> NOTIFY
    NOTIFY -->|email| OPS
    OPS -->|"confirm Punch or Reject"| APPROVE
    APPROVE -->|"create order"| EE
    OPS -->|"Flow A: manual punch"| EE
    EE --> FUL
    EE -->|"scheduled order sync"| TRACK
    TRACK -.->|"punch history"| CMS
    CMS -.-> SHADOW

    classDef external fill:#f4f4f4,stroke:#666,stroke-dasharray:5 3,color:#111
    classDef human fill:#fff3cd,stroke:#8a6d1d,color:#111
```

## Workflow breakdown

| Workflow | Path | Order created by | State at snapshot |
|---|---|---|---|
| [Flow A](docs/04-flow-a.md) | Ingest → compare expected and punched lines → email exceptions | Operations, by hand | Running on schedule |
| [Flow B](docs/05-flow-b.md) | Ingest → `PO_RAW` → validate → snapshot → email → approve → punch → verify | System, after approval | Live |
| [Amended PO](docs/06-amended-po-workflow.md) | Version → detect material change → validate → approve → punch | System, after approval | Running on schedule |
| [Customer Master](docs/09-customer-master-resolution.md) | History → address evidence → directory → hold | Creates nothing | Shadow mode |

## Technology stack

| Area | Technology |
|---|---|
| Language | Python, SQL |
| Data | Snowflake (views, scheduled tasks, snapshots) |
| Compute | Google Cloud Run jobs and services |
| Scheduling | Cloud Scheduler, Snowflake tasks, Apps Script triggers |
| Secrets and delivery | Secret Manager, Cloud Build, container image registry, Cloud Logging |
| Integrations | EasyEcom REST API, channel portals and APIs, email, Google Sheets, managed data pipeline |
| Interfaces | Email notifications, approval web pages, Streamlit dashboard |

## Technical highlights

| Problem | Technique | Details |
|---|---|---|
| Mappings change over time | Validity-dated join, then window-function ranking | [As-of joins](docs/15-implementation-patterns.md#reference-data-as-of-the-business-date) |
| Repeated and multi-invoice records | Latest row per key, aggregated at order grain | [Deduplication](docs/15-implementation-patterns.md#latest-row-per-business-key) |
| Consumers need consistent results | Live view materialised by a scheduled task | [Snapshots](docs/15-implementation-patterns.md#live-view-and-scheduled-snapshot) |
| Changing a view that drives decisions | Anchor checks, backup, test read, restore | [Guarded changes](docs/15-implementation-patterns.md#guarded-changes-to-a-live-view) |
| Rounding must be reproducible (demonstration) | Integer minor units, checked against Python | [Fixed-point arithmetic](docs/15-implementation-patterns.md#fixed-point-money-arithmetic) |
| Repeat actions must be safe (recommended) | Conditional update to claim work | [Atomic claim](docs/15-implementation-patterns.md#atomic-claim-before-side-effects) |

One example from [`sql/03_validation.sql`](sql/03_validation.sql): a location routes only when every directory row agrees.

```sql
CREATE VIEW unambiguous_zone AS
SELECT upper(location) AS location, min(upper(zone)) AS zone
FROM zone_directory
GROUP BY upper(location)
HAVING count(DISTINCT upper(zone)) = 1;
```

The SQL in this repository is independently written DuckDB over fictional data, so it runs locally.

## Engineering challenges

| Challenge | Design principle |
|---|---|
| Heterogeneous ingestion | Contain source-specific behaviour at the edge |
| Channel-specific price and tax semantics | Make the meaning of every money field explicit |
| Temporal SKU mapping | Join reference data as of the business date |
| Data-driven warehouse routing | Route from data and refuse ambiguity |
| Idempotent processing | Choose the unit of idempotency deliberately |

Ten are written up, with problem, difficulty and approach, in [Engineering challenges](docs/12-engineering-challenges.md).

## Production impact

- Eleven procurement channels covered.
- Flow B live for six marketplace channel programmes.
- Flow A and amended PO workflows running on schedule at the snapshot date.
- Scheduled validation snapshots feeding notifications and approvals.
- API-driven order execution behind a human approval step.

No time-saving, accuracy, uptime or financial figures are claimed.

## My contribution

I worked on **building and operating** the workflows, integrations, validation logic, automation and supporting infrastructure.

I did **not** solely own the business rules, the punch decisions, third-party platforms or the company's wider technology stack. Details: [Impact and contribution](docs/14-impact-and-contribution.md).

## Repository navigation

| # | Document |
|---|---|
| 01 | [System overview](docs/01-system-overview.md) |
| 02 | [Business problem](docs/02-business-problem.md) |
| 03 | [System architecture](docs/03-system-architecture.md) |
| 04 | [Flow A](docs/04-flow-a.md) |
| 05 | [Flow B](docs/05-flow-b.md) |
| 06 | [Amended PO workflow](docs/06-amended-po-workflow.md) |
| 07 | [Validation Engine](docs/07-validation-engine.md) |
| 08 | [Human-in-the-loop approval](docs/08-human-in-the-loop-approval.md) |
| 09 | [Customer Master resolution](docs/09-customer-master-resolution.md) |
| 10 | [Cloud infrastructure](docs/10-cloud-infrastructure.md) |
| 11 | [Data model and workflow state](docs/11-data-model-and-workflow-state.md) |
| 12 | [Engineering challenges](docs/12-engineering-challenges.md) |
| 13 | [Production operations](docs/13-production-operations.md) |
| 14 | [Impact and contribution](docs/14-impact-and-contribution.md) |
| 15 | [Implementation patterns](docs/15-implementation-patterns.md) |

Also: [`diagrams/`](diagrams/) (Mermaid sources), [`examples/`](examples/README.md) (demonstrations), [`sql/`](sql/README.md) (runnable SQL), [`tests/`](tests/), [architecture preview image](assets/architecture-preview.png).

## Running the synthetic demonstrations

Python 3.10 or newer. The Python engines use only the standard library. The SQL demonstration also needs DuckDB.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

python examples/validation_example.py
python examples/approval_workflow.py
python examples/customer_resolution.py
python examples/sql_demo.py
```

## Testing

```bash
pytest
```

The tests cover validation outcomes, missing SKU mappings, ingestion errors, invalid state transitions, duplicate approvals, concurrent clicks and customer matching with fallbacks. SQL tests check parity with the Python engine on seeded random orders and boundary values, plus reconciliation, revision classification and the atomic claim. All of them test demonstration code only.

## Security and confidentiality

- No credentials, keys, internal identifiers, personal data, customer data, proprietary source code, internal SQL or screenshots are included.
- Names such as Marketplace A, Warehouse North and every value in the examples are placeholders or inventions. Business thresholds are fictional.
- Third-party product names are used only to describe integrations. No affiliation or endorsement is implied.
- If you believe something here should not be public, please open an issue without repeating the sensitive detail.

## Licence

The original content of this repository is provided under the [MIT License](LICENSE).
