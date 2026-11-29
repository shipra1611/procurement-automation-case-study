# Validation Engine

The Validation Engine is implemented as SQL views in Snowflake. It returns one row per PO line with every check side by side, so an approver sees all problems at once.

All products, thresholds, rates and amounts on this page are **fictional** and match the code in [`examples/`](../examples/README.md). Real business thresholds are deliberately not published.

## Status semantics

| Status | Meaning |
|---|---|
| `PASS` | The check ran and succeeded, **or** the rule does not apply to this channel or line and is treated as passed |
| `FAIL` | The check ran and found a problem |
| `NOT_CHECKED` | The data needed to decide is missing or inconclusive |

Two consequences matter in operations:

- `PASS` does not always mean "verified". Exempt channels and excess lines pass by rule.
- `NOT_CHECKED` is not a failure by itself, but a channel's policy may still route it to review. For example, an upstream checker may not have run yet when the notification job starts.

Mapping state is reported separately as `MAPPED` or `NOT_MAPPED`.

## Demonstration inputs

| Line | Product (fictional) | Qty | PO MRP | Tax-inclusive PO price | Margin | Tax |
|---|---|---:|---:|---:|---:|---:|
| 1 | Aurora Face Serum | 40 | 500.00 | 375.00 | 25% | 12% |
| 2 | Cedar Body Lotion | 60 | 300.00 | 179.00 | 40% | 12% |

## 1. SKU mapping

The mapper links a channel SKU code to an internal SKU and carries margin, tax rate and a validity window. A preferred row beats a plain row, then the newest start date wins. The PO date must fall inside the window.

A line with no applicable row is `NOT_MAPPED`: there is no trustworthy tax rate or expected price, and a "SKU not in the mapper" alert is raised in the flows that use it. Common causes are a missing row, a different channel spelling or a start date later than the PO date.

## 2. MRP validation

Compare the PO MRP with the newest product-master MRP for the mapped SKU.

- **Passes** when the two values agree, or when the rule is switched off for that channel.
- **Cannot be judged** (`NOT_CHECKED`) when the PO carries no MRP.
- **Fails** in every remaining case.

Example: PO MRP 450.00 against master MRP 500.00 is `FAIL`.

## 3. Expected price and margin validation

```text
expected landing price = round(master MRP × (1 − margin), 2)
line 1: 500.00 × 0.75 = 375.00
line 2: 300.00 × 0.60 = 180.00
```

Actual side, from a tax-inclusive source price:

```text
line 2 unit cost     = round(179.00 / 1.12, 2)        = 159.82
line 2 landing price = round(159.82 × 1.12, 2)        = 179.00
line 2 value         = round(60 × 159.82 × 1.12, 2)   = 10,739.90
```

The line value is rounded from the pre-tax cost, so it can differ slightly from quantity × rounded landing price.

The line result is decided in this priority:

1. Exempt channels and excess lines are accepted by rule.
2. Without an expected price, the result is `NOT_CHECKED`.
3. A per-unit gap within the allowance (demo: 0.50) is a `PASS`.
4. A larger gap is still accepted if the order as a whole is within tolerance.
5. Anything else is a `FAIL`.

## 4. PO-level price tolerance

Over non-excess lines that have an expected price:

```text
A = Σ (actual landing price × quantity)
E = Σ (expected landing price × quantity)
shortfall = max(E − A, 0)
```

The limits are **asymmetric**. An amount above expected is allowed up to a percentage. An amount below expected must satisfy both a percentage limit and an absolute cap.

| Demo limit | Value |
|---|---|
| Above expected | at most 3% of E |
| Below expected | at most 2% of E **and** at most 2,500 |

### Passing case

```text
A = 40 × 375.00 + 60 × 179.00 = 25,740.00
E = 40 × 375.00 + 60 × 180.00 = 25,800.00
shortfall = 60.00 (0.23% of E)  →  PASS
```

Line 2 is 1.00 per unit short, beyond the per-unit tolerance, yet passes because the order total absorbs it.

### Failing case: line 2 priced at 168.00

```text
A = 15,000.00 + 10,080.00 = 25,080.00
shortfall = 720.00 (2.79% of E)  →  FAIL
line 1 → PASS (exact)    line 2 → FAIL
```

If E is empty or zero the result is `NOT_CHECKED`.

## 5. GST validation

This check is a **tax registration cross-check**. A separate scheduled job reads PO emails, extracts the shipping location, postal code and tax registration number, compares it with the company registration for the zone and logs the outcome.

| Checker outcome | Result |
|---|---|
| Match | `PASS` |
| Mismatch | `FAIL` |
| Insufficient data, empty or not yet run | `NOT_CHECKED` |
| Channel exempt from the check | `PASS` |

The view also surfaces the correct registration to use where it can determine one unambiguously. Tax rates come from the SKU mapper and feed the price derivation above.

## 6. Minimum Order Value

The PO total, excluding excess lines, must reach the minimum (demo: 3,000). Some channels are exempt.

## 7. Warehouse and location validation

| Step | Rule |
|---|---|
| Hub check | For a hub-based channel, the hub code must exist in the hub reference list |
| Zone | Derived per channel from a dispatch or ship-from name, the customer directory or a location-to-zone mapping |
| Ambiguity | A location that does not resolve to exactly one usable zone gets no zone |
| Warehouse key | Derived from zone and channel (generically, Warehouse North or Warehouse South) |
| Customer | Looked up per channel and PO |

A missing customer, location or warehouse key is an exception reason.

## What makes a PO an exception

In Flow B, any `FAIL` among MRP, price, tax registration, minimum order value or PO tolerance, or a missing customer, location or warehouse key, sends the PO to the exceptions email. The email still offers Punch: the system informs the decision and a person makes it. The hub check is reported as its own status, separate from these triggers.

The demonstration code also routes unmapped lines to exceptions, as the amended workflow does.

## Verifying a new price path

Validation compares values derived from shared reference data, so a new channel or a changed price rule is also reconciled against the order system: the first order's total, unit price and tax line are checked there before further orders are processed.
