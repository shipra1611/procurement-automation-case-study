# Data model and workflow state

This is a **conceptual** model written for this case study. It is not the internal schema.

## Layers

| Layer | Contents | Nature |
|---|---|---|
| Landing | Raw PO data, one area per channel | Written by collectors and pipelines |
| Unified lines | `PO_RAW` for Flow B; order-data and expected-line views for Flow A | Derived views |
| Validation | Live validation views and their snapshots | Derived, then materialised on a schedule |
| Memory and logs | Tokens, notification logs, checker results, synced orders, mapping history, dashboard snapshot, shadow results | State that outlives a job run |

Test data belongs only in the landing layer, so that it flows through the same logic as real data.

## Conceptual entities

| Entity | Identified by | Key information |
|---|---|---|
| PO line | channel, PO number, SKU | quantity, MRP, prices, tax, value, location, dates |
| Amended PO line | PO line plus version | revised values; version 0 is the baseline |
| SKU mapping | channel and channel SKU, with validity | internal SKU, margin, tax rate |
| Validation result | PO line | check statuses, zone, warehouse, customer |
| Approval token | token | channel, PO, status, recipient, created time |
| Notification log | workflow and PO | what was already sent |
| Order copy | invoice fetch | order payload, warehouse, fetch time |
| Shadow resolution | channel and PO | customer, rule, confidence, reason, actual customer |

## Approval token state

Documented production statuses:

```mermaid
stateDiagram-v2
    accTitle: Documented approval token states
    accDescr: A pending token is resolved as punched or rejected.
    state "rejected" as Rejected
    [*] --> PENDING : notify job creates token
    PENDING --> PUNCHED : confirmed Punch
    PENDING --> Rejected : confirmed Reject
    PENDING --> [*] : deleted before a re-send
    PUNCHED --> [*]
    Rejected --> [*]
```

The demonstration inserts an `APPROVED` state between `PENDING` and `PUNCHED` to model the gap between a decision and a confirmed order. See [Human approval](08-human-in-the-loop-approval.md).

## Modelling rules that prevent wrong answers

| Rule | Why |
|---|---|
| Keep only the latest fetch per invoice | Repeated syncs create several copies |
| Count distinct orders, not rows | One order can have several invoices |
| Take an order total once per order | The same total repeats on every invoice |
| Judge a PO with the mapping valid on its date | A later rename must not change old results |
| Capture mapping history only when the sheet changes and looks complete | A half-empty sheet must never become history |
| Exclude excess lines from totals | They are not part of the commercial total |
| Normalise identifiers before joining | Padding and invisible characters break matches |
