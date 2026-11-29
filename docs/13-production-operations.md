# Production operations

The first four sections describe **documented capabilities**. Recommendations are listed separately at the end.

## Scheduled workloads

| Workload | Cadence |
|---|---|
| Channel collectors | From daily to several times a day, per channel |
| Tax registration checker | Hourly |
| Flow B validation snapshot | Every 15 minutes during operating hours |
| Flow B notifications and punch alerts | Four times a day |
| Flow A notifications and summary | Several times a day |
| Amended PO ingestion | Twice a day; one channel also watched every few hours |
| Order sync | Hourly |
| Inventory sync | Every two hours |
| PO tracking sheet sync | Several times a day |
| Dashboard snapshot | Every 30 minutes |
| SKU mapping history capture | Every 30 minutes, when changed |
| API token cache maintenance | Every few hours |
| Customer Master resolver | Run manually in shadow mode |

## Monitoring and logging

- Job execution history and cloud logs.
- Snowflake task history for refresh failures.
- A chat message after each order sync.
- Failure emails from a portal collector.
- Punch alerts on quantity or line-item differences.
- A dashboard with PO counts, mapping inputs, source data and job views.
- A short morning check: did the main jobs succeed, is the snapshot fresh, did POs arrive per channel, what is waiting for approval and for how long, and which mappings are missing.

## Retries and re-execution

Recovery is deliberate re-execution rather than automatic retry or backoff:

- run a job or refresh task on demand,
- re-send a notification only after verifying no order exists and removing pending tokens,
- rely on token and notification logs to suppress repeats,
- note that the notify job looks back only a short window, so older POs cannot be re-sent that way.

## Reconciliation

| Check | Compares |
|---|---|
| Flow A expected vs punched | Channel quantities against EasyEcom lines |
| Flow B punch alert | Punched quantities and line items against the PO |
| First-punch checklist (manual) | Warehouse, customer, order count, total and tax |
| Shadow scorecard | Resolver choice against the customer actually used |

## Troubleshooting guide

| Symptom | Likely cause | Response |
|---|---|---|
| Warehouse not found | New location or dispatch name | Add the mapping, refresh, re-send safely |
| Only tax check is `NOT_CHECKED` | Checker had not run, or channel should be exempt | Check the checker log and channel rule |
| SKU not in mapper | Missing row, spelling or validity date | Fix the mapping; the original email is not re-sent automatically |
| PO never emailed | Not ingested, channel disabled, outside lookback, already tokened, stale snapshot or missing dates | Check in that order |
| Several rows for one PO | Multiple invoices on one order | Count distinct orders |
| Schedule seems not to have run | Time zone confusion | Convert to local time |

Diagnosis starts by comparing the live validation view with the snapshot for one PO. If only the snapshot is wrong, the refresh is the problem.

## Safe testing

Test data uses obviously fake PO numbers, enters only at the landing layer and is protected from notification by pre-creating a token. A punch creates a real order, so test orders must be cancelled and test rows removed.

## Recommendations for future work

These are suggestions, **not** implemented capabilities:

1. Automatically compare order totals with PO values after every punch.
2. Check that PO value equals the sum of quantity and price.
3. Block a second order for a PO that already has a live one.
4. Add bounded, idempotent retries with backoff.
5. Alert on stale snapshots and suspended or failed tasks.
6. Keep every business rule in versioned reference tables.
7. Apply mapping validity filtering before ranking candidate rows.
8. Test validation views against fixed fixtures before deployment.
