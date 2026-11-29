# Customer Master resolution

Every PO must be punched to one customer record under one warehouse. Choosing the wrong record sends an order to the wrong billing or shipping entity.

> **Shadow mode.** At the snapshot, the resolver was a Python process run outside the production scheduler. It wrote answers to a result table that no live workflow read. Flow A and Flow B still used a manually maintained customer directory.

```mermaid
flowchart TB
    accTitle: Customer Master resolution
    accDescr: A shadow-mode resolver tries punch history, location evidence and a manual directory, otherwise it holds the PO with a reason.

    PO["PO location facts<br/>site code, location key, postal code,<br/>tax ID, shipping address"]

    subgraph SHADOW["Python resolver in shadow mode"]
        R1["1. Team punch history<br/>clear recent majority?"]
        R2["2. Postal code, tax ID and address<br/>(skipped for some channels)"]
        R3["3. Broader history and<br/>site-name rules"]
        R4["4. Manual directory<br/>entry exists?"]
        HOLD["Hold with a reason<br/>for a person"]
        OUT["Customer, rule, confidence<br/>and explanation"]
    end

    RES[("Shadow result table<br/>no live consumer")]
    SCORE["Scorecard against<br/>customers actually used"]
    DIR[("Manual customer directory")]
    LIVE["Live Flow A and Flow B<br/>customer lookup"]

    PO --> R1
    R1 -->|yes| OUT
    R1 -->|no| R2
    R2 -->|resolved| OUT
    R2 -->|no| R3
    R3 -->|resolved| OUT
    R3 -->|no| R4
    R4 -->|yes| OUT
    R4 -->|no| HOLD
    OUT --> RES
    HOLD --> RES
    RES --> SCORE
    DIR -.-> R4
    DIR ==>|"current production path"| LIVE
```

## Design approach

The resolver derives its answer from evidence, led by the customers the team has actually used for a site, and explains each answer. It is evaluated with a **time-respecting backtest**: each historical PO is resolved only from earlier POs and scored against the customer really used, so no future information leaks into the result.

## Resolution order

| Order | Evidence | Safeguards |
|---|---|---|
| 1 | The team's own recent punches: by site code, then location key with postal code, then location key | Requires a minimum count and a clear majority share in a recent window; ties do not answer; a postal-code mismatch blocks the key-only rule |
| 2 | Postal code, buyer tax registration and street words from the shipping address | Text is normalised first; confidence depends on which signals agree |
| 3 | Older history rules, and a site-name match for a never-punched site | Used when stronger evidence is absent |
| 4 | Manual directory | Only when nothing else answered |
| 5 | Hold | The PO is held with a reason |

Notes on behaviour:

- When history and the directory differ, the explanation records it for review.
- Several equally good records for one site are settled by a tie-break by default, with a configuration option to hold instead. The demonstration holds.
- A PO missing both postal code and address is not held for that reason alone.
- First orders from a new site are the hardest cases, because there is no history.

## Marketplace-specific rules

| Rule | State |
|---|---|
| Some channels skip address-based matching | Configurable in the resolver |
| Per-channel restrictions on which customer entities are eligible | Planned as configuration; **no entity filter** was applied at the snapshot |

## Read-only by design

The resolver never creates customer records and is given no order-system credentials. It reports sites that look new so a person can act.

## Shadow operation

Each run records the chosen customer, the rule, a confidence level, a human-readable reason and, where known, the customer actually punched. A scorecard counts same, different and held per channel.

Two cautions when reading it:

- For channels punched **from** the directory, "same as punched" only shows agreement with the directory, not correctness. Hand-punched channels are the meaningful test.
- Result writes replace a whole date range across all channels, so channel-filtered runs are used for reading only.

## Planned next steps

Add the entity configuration, run shadow daily against an acceptance threshold, schedule it as a cloud job with managed secrets, and only then point live lookups at its results.

The simplified, fictional version is in [`customer_resolution.py`](../examples/customer_resolution.py).
