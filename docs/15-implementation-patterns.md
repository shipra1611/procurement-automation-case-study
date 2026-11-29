# Implementation patterns

The techniques underneath the [design challenges](12-engineering-challenges.md). Snippets are short, generic and written for this repository. They are not production code or production SQL.

Each section is labelled:

- **In the system:** the platform uses this technique. The snippet is an independent illustration of it.
- **Demonstration only:** shown or recommended here. Do not read it as a description of the platform.

| Pattern | Status | Runnable here |
|---|---|---|
| [Latest row per business key](#latest-row-per-business-key) | In the system | `sql/04_order_reconciliation.sql` |
| [Reference data as of the business date](#reference-data-as-of-the-business-date) | In the system | `sql/02_priced_lines.sql` |
| [Order-level results on every line](#order-level-results-on-every-line) | In the system | `sql/03_validation.sql` |
| [Normalise identifiers before joining](#normalise-identifiers-before-joining) | In the system | `po_ingestion.py` |
| [Live view and scheduled snapshot](#live-view-and-scheduled-snapshot) | In the system | No |
| [Guarded changes to a live view](#guarded-changes-to-a-live-view) | In the system | No |
| [Shared API token cache](#shared-api-token-cache) | In the system | No |
| [Revision comparison](#revision-comparison) | In the system, fingerprint variant is demonstration only | `sql/05_amendment_detection.sql` |
| [Fixed-point money arithmetic](#fixed-point-money-arithmetic) | Demonstration only | `sql/02_priced_lines.sql` |
| [Atomic claim before side effects](#atomic-claim-before-side-effects) | Demonstration only | `sql/06_approval_claim.sql` |
| [SQL and Python parity tests](#sql-and-python-parity-tests) | Demonstration only | `tests/test_sql_parity.py` |

## Latest row per business key

**In the system.** Collectors and pipelines can deliver the same record more than once, so reads pick one row per key with a window function.

```sql
SELECT *
FROM invoice_pull
QUALIFY row_number() OVER (
    PARTITION BY invoice_ref
    ORDER BY retrieved_at DESC
) = 1;
```

The choice of key is the real decision. An order can carry several invoices, so counting invoice rows as orders overstates the count and repeats order totals. The demonstration aggregates to one row per order before summing to PO level.

## Reference data as of the business date

**In the system** as a validity-dated mapping join. The ranking rule below belongs to the demonstration.

```sql
LEFT JOIN sku_mapping AS m
       ON m.channel_sku = line.channel_sku
      AND line.po_date >= m.valid_from
      AND (m.valid_to IS NULL OR line.po_date <= m.valid_to)
QUALIFY row_number() OVER (
    PARTITION BY line.po_number, line.line_no
    ORDER BY m.preferred DESC NULLS LAST, m.valid_from DESC NULLS LAST
) = 1
```

- The date test sits in the join condition. In a `WHERE` clause it would silently drop unmapped lines.
- Ranking happens after the validity filter, so an expired preferred row cannot win.
- A line with no match survives as `NOT_MAPPED` and can be reported.

The system also keeps dated copies of mapping data, with a completeness check so that a partial load is not recorded as history.

## Order-level results on every line

**In the system.** Tolerance and minimum order value are properties of a whole PO, while the review screen works line by line. Aggregate once per PO, then join the result back.

```sql
WITH po AS (
    SELECT po_number,
           sum(landing_minor * quantity)  AS actual_minor,
           sum(expected_minor * quantity) AS expected_minor
    FROM priced_line
    WHERE NOT is_excess AND expected_minor IS NOT NULL
    GROUP BY po_number
)
SELECT line.*, po.actual_minor, po.expected_minor AS po_expected_minor
FROM priced_line AS line
LEFT JOIN po USING (po_number);
```

Both sides of the comparison must cover the same set of lines. Filtering one sum and not the other produces a difference that means nothing.

## Normalise identifiers before joining

**In the system.** Codes copied through spreadsheets and portals pick up case differences, padding and non-breaking spaces that look identical on screen.

```sql
upper(trim(replace(channel_sku, chr(160), ' ')))
```

Apply the same expression on both sides of every join, ideally once at the ingestion boundary. Address text used for location matching is normalised in the same spirit.

## Live view and scheduled snapshot

**In the system.** Validation logic lives in a view. A Snowflake task calls a stored procedure on a schedule to materialise it, and consumers read the snapshot.

```sql
-- Illustrative Snowflake syntax. Not executed by this repository.
CREATE OR REPLACE TASK refresh_validation_snapshot
    WAREHOUSE = demo_wh
    SCHEDULE = '15 MINUTE'
AS
    CALL refresh_validation_snapshot_proc();
```

| Benefit | Cost |
|---|---|
| Consumers see one consistent result | Results lag behind the source data |
| An approver can be shown what was validated | A stalled refresh looks like "no change" |
| The expensive query runs on a known schedule | Freshness needs its own monitoring |

The dashboard similarly reads a prepared table that is rebuilt with `INSERT OVERWRITE`.

## Guarded changes to a live view

**In the system.** A view that drives order decisions is edited defensively:

1. Read the current definition with `GET_DDL`.
2. Require every text anchor to occur exactly once. Otherwise stop without changing anything.
3. Save the existing definition as a backup view.
4. Replace the view, keeping grants with `COPY GRANTS`.
5. Run a test read.
6. Restore the previous definition if the read fails.

Editing the live definition, instead of re-running an older script, avoids overwriting changes made since that script was written.

## Shared API token cache

**In the system.** Scheduled jobs and services share one cached API token per location. The stored expiry is deliberately clipped to less than the provider's lifetime, so a token is replaced before it can lapse mid-run.

```text
token = cache.read(location)
if token is missing or now >= token.stored_expiry:
    token = provider.authenticate(location)
    cache.write(location, token, stored_expiry = now + less_than_real_lifetime)
return token
```

The token is a credential: restrict access to the cache and keep its value out of logs.

## Revision comparison

**In the system,** amended POs are compared with the earlier version using `LAG`, and a revision that changes only the expiry date is skipped.

**Demonstration only:** the query in `sql/05_amendment_detection.sql` builds one canonical string per version, so that an added or removed line also counts as a change.

```sql
SELECT po_number, version,
       content <> lag(content) OVER (PARTITION BY po_number ORDER BY version) AS changed
FROM version_fingerprint;
```

A revision with no predecessor yields `NULL` here. The full query reports that case explicitly instead of treating it as unchanged.

## Fixed-point money arithmetic

**Demonstration only.** The system rounds money to two decimal places. The demonstrations go further to make results exactly reproducible in two languages: Python uses `Decimal` with half-up rounding, and the SQL uses integer minor units and basis points.

```sql
CREATE MACRO half_up(num, den) AS (2 * (num) + (den)) // (2 * (den));

-- Pre-tax unit cost from a tax-inclusive price.
half_up(price_minor * 10000, 10000 + tax_bp)
```

The macro is valid for non-negative values only.

**Where you round changes the answer.** For 40 units at a tax-inclusive 375.00 and 12% tax:

| Step | Result |
|---|---|
| Unit cost, rounded | 334.82 |
| Line value from the rounded unit cost, with tax | 14999.94 |
| Quantity multiplied by the original price | 15000.00 |

Neither figure is wrong in isolation. Two systems that choose differently will disagree, so the rounding points belong in the specification.

Percentage limits are compared by cross-multiplication, which needs no division:

```sql
(actual - expected) * 10000 <= max_over_bp * expected
```

## Atomic claim before side effects

**Demonstration only.** This is a recommended design that goes further than the platform's [per-token guard](08-human-in-the-loop-approval.md). Reading a status and then writing it leaves a gap for a second request. A conditional update closes that gap for one token:

```sql
UPDATE approval_token
SET status = 'APPROVED'
WHERE token = $token AND status = 'PENDING'
RETURNING token;
```

| Concern | What it needs |
|---|---|
| Two tokens for one PO | A uniqueness rule on the active claim per PO, or serialised processing |
| Concurrent transactions | Verification of the target database's isolation and locking behaviour |
| `RETURNING` support | Dialect-specific. Elsewhere, check the affected row count |
| Declared unique keys | Confirm the database enforces them. Snowflake standard tables do not |
| A lost API response | Look up the order downstream before any retry |

## SQL and Python parity tests

**Demonstration only.** Two implementations of one rule set drift unless something compares them.

- Seeded random orders cover mapped and unmapped codes, expired and overlapping mappings, ambiguous locations, missing values and excess lines.
- Hand-written cases sit exactly on each tolerance limit and one minor unit beyond it, where random data rarely lands.
- Line statuses, prices, order values, routing and warehouse must match exactly.

The generator gives competing mapping rows distinct start dates. Real data would need a deterministic tie-breaker agreed by both implementations.
