# Amended PO workflow

**Scope:** revised POs from the four quick-commerce channels
**State on 23 November 2026:** running on schedule

```mermaid
flowchart TB
    accTitle: Amended PO workflow
    accDescr: Revised purchase orders are versioned, filtered, validated and approved before punching.

    SRC["Revised PO emails<br/>and channel portals"]:::external
    SCRIPT["Scripted ingestion<br/>twice a day"]
    WATCH["Warehouse tasks for one channel<br/>save baseline, watch for changes"]
    VER[("Versioned amended PO lines<br/>version 0 = baseline")]
    DIFF{"Compare with<br/>prior version"}
    SKIP["Skip<br/>expiry date only"]
    BASE["Baseline only<br/>never emailed or punched"]
    LIVE["Amended validation<br/>live view"]
    SNAP[("Amended validation snapshot")]
    NOTIFY["Amended notify job<br/>Ready or Exceptions"]
    OPS(["Approver"]):::human
    SVC["Approval pages"]
    EE["EasyEcom API"]:::external

    SRC --> SCRIPT --> VER
    SRC --> WATCH --> VER
    VER -->|"version 0"| BASE
    VER -->|"later versions"| DIFF
    DIFF -->|"only expiry changed"| SKIP
    DIFF -->|"price, MRP, quantity<br/>or other change"| LIVE
    LIVE --> SNAP --> NOTIFY -->|email| OPS
    OPS -->|"confirm"| SVC -->|"punch whole PO"| EE

    classDef external fill:#f4f4f4,stroke:#666,stroke-dasharray:5 3,color:#111
    classDef human fill:#fff3cd,stroke:#8a6d1d,color:#111
```

## Why revisions need their own path

A revised PO is not a new PO. The system must know what changed, ignore changes that do not matter, avoid acting on the original again and re-run validation and routing on the new content.

## Versioning

- One record per PO line per amendment version.
- **Version 0** is the original, stored only as a comparison baseline. It is never emailed or punched.
- Later versions are candidates for validation.

## Ingestion

| Route | Behaviour |
|---|---|
| Scripted ingestion | Reads revision emails and portal data twice a day |
| Warehouse tasks for one channel | Save the baseline when the PO appears in a Flow A exception, then watch it for changes over a limited window, several times a day |
| Revision-email script for that channel | Captures explicitly revised mails |

## Change detection

Each version is compared with the one before it.

| Change | Outcome |
|---|---|
| Expiry date only | Skipped |
| MRP, price, quantity or other material change | The **whole PO** goes to validation and approval |

Sending the whole PO keeps the order internally consistent; approvers never punch a partial delta.

```text
v0  SKU-DEMO-001 qty 40 price 375.00 expiry 2030-02-01   baseline
v1  SKU-DEMO-001 qty 40 price 375.00 expiry 2030-02-08   skipped (expiry only)
v2  SKU-DEMO-001 qty 36 price 375.00 expiry 2030-02-08   validated and notified
```

## Validation, notification and punch

- A dedicated validation chain (raw revisions, live validation view, snapshot table) keeps amended data separate from first-time POs.
- Warehouse routing follows the zone and warehouse rules. For one channel, location is taken from the original PO's portal data.
- Any MRP, price, tax registration, mapping or minimum order value mismatch puts the whole PO in the exceptions email, as does a missing customer, warehouse or warehouse key.
- Ready POs can be handled individually or with Punch All and Reject All.
- Punch pages are served through the approval layer.
