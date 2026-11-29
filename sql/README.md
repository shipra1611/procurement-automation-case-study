# SQL demonstrations

Independently written DuckDB SQL over fictional data. These are **not** production queries or schemas. The system itself runs on Snowflake; DuckDB is used here so anyone can execute the examples locally.

| File | Technique |
|---|---|
| [`01_schema.sql`](01_schema.sql) | Integer minor units and basis points |
| [`02_priced_lines.sql`](02_priced_lines.sql) | As-of join, `QUALIFY` ranking, exact half-up rounding macro |
| [`03_validation.sql`](03_validation.sql) | Filtered aggregates, cross-multiplied percentage limits, ambiguity-safe routing |
| [`04_order_reconciliation.sql`](04_order_reconciliation.sql) | Latest-per-key, order grain, full outer join reconciliation |
| [`05_amendment_detection.sql`](05_amendment_detection.sql) | Version fingerprints and `LAG` |
| [`06_approval_claim.sql`](06_approval_claim.sql) | Atomic conditional claim (recommended design) |

Run from the repository root after `pip install -r requirements-dev.txt`:

```bash
python examples/sql_demo.py
pytest tests/test_sql_parity.py tests/test_sql_patterns.py
```

The parity tests run the same randomly generated orders through the SQL views and the Python engine and require identical results.
