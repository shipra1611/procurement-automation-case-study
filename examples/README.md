# Synthetic demonstrations

These are small, independently written teaching models. They are **not** copies of any production code. They contain no real data and make no network calls.

| File | Demonstrates |
|---|---|
| [`synthetic_po.json`](synthetic_po.json) | A fictional channel payload |
| [`po_ingestion.py`](po_ingestion.py) | Parsing, normalisation and explicit per-channel price semantics |
| [`validation_example.py`](validation_example.py) | Mapping, MRP, expected price, tax registration, minimum order value, PO tolerance and routing |
| [`approval_workflow.py`](approval_workflow.py) | `PENDING`, `APPROVED`, `REJECTED`, `PUNCHED`, duplicate protection and retry reconciliation |
| [`customer_resolution.py`](customer_resolution.py) | History, address and directory fallbacks, holds and a shadow scorecard |
| [`sql_demo.py`](sql_demo.py) | The same validation rules executed as [SQL views](../sql/README.md) in DuckDB |

Run from the repository root (`sql_demo.py` needs `pip install -r requirements-dev.txt`):

```bash
python examples/validation_example.py
python examples/approval_workflow.py
python examples/customer_resolution.py
python examples/sql_demo.py
```

## How the demonstrations differ from the documented system

| Topic | Demonstration | Documented system |
|---|---|---|
| Validation | Python functions and DuckDB views | SQL views in Snowflake |
| Thresholds, margins, tax rates | Invented | Not published |
| Channel exemptions | Not modelled | Some channels skip specific checks |
| Mapping selection | Filters by validity date before ranking; single join | Preferred-row ranking with a secondary join |
| Approval states | Adds `APPROVED` | `PENDING`, `PUNCHED`, rejected |
| Duplicate guard | Per token and per PO | Per token, plus a runbook |
| Storage | In memory | Warehouse tables |
| Customer rules | Reduced and generic | More rules, tie-breaks and configuration |
