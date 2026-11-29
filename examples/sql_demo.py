"""Run the demonstration SQL in DuckDB on the same data as the Python engine.

Requires ``duckdb`` (see requirements-dev.txt). Run from the repository root:

    python examples/sql_demo.py
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Sequence

import duckdb

from po_ingestion import CHANNEL_PRICE_BASIS, PurchaseOrder, load_purchase_order
from validation_example import ReferenceData, ValidationPolicy, demo_reference_data

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
VALIDATION_SCRIPTS = ("01_schema.sql", "02_priced_lines.sql", "03_validation.sql")


def minor(value: Decimal | None) -> int | None:
    """Convert money to minor units, or a percentage to basis points."""
    if value is None:
        return None
    scaled = value * 100
    if scaled != scaled.to_integral_value():
        raise ValueError(f"more than two decimal places: {value}")
    return int(scaled)


def connect(*scripts: str) -> duckdb.DuckDBPyConnection:
    """Open an in-memory database and run the named SQL files."""
    con = duckdb.connect()
    for name in scripts:
        con.execute((SQL_DIR / name).read_text(encoding="utf-8"))
    return con


def load_validation_database(
    orders: Sequence[PurchaseOrder],
    reference: ReferenceData,
    customer_id: str | None,
    policy: ValidationPolicy = ValidationPolicy(),
) -> duckdb.DuckDBPyConnection:
    """Create the validation views and load orders plus reference data."""
    con = connect(*VALIDATION_SCRIPTS)

    def insert(table: str, rows: Sequence[tuple]) -> None:
        if rows:
            marks = ", ".join("?" * len(rows[0]))
            con.executemany(f"INSERT INTO {table} VALUES ({marks})", rows)

    insert("channel_profile", [(c, b.value) for c, b in CHANNEL_PRICE_BASIS.items()])
    insert("po_header", [
        (o.po_number, o.channel, o.po_date, o.ship_to,
         o.tax_registration_on_po, customer_id)
        for o in orders
    ])
    insert("po_line", [
        (o.po_number, number, line.channel_sku, line.quantity, minor(line.mrp),
         minor(line.source_price), line.is_excess)
        for o in orders
        for number, line in enumerate(o.lines, start=1)
    ])
    insert("sku_mapping", [
        (m.channel, m.channel_sku, m.internal_sku, minor(m.margin_pct),
         minor(m.tax_rate_pct), m.valid_from, m.valid_to, m.preferred)
        for m in reference.mappings
    ])
    insert("product_master", [(s, minor(v)) for s, v in reference.master_mrp.items()])
    insert("zone_directory", list(reference.zone_rows))
    insert("zone_profile", [
        (zone, warehouse, reference.registration_by_zone.get(zone))
        for zone, warehouse in reference.warehouse_by_zone.items()
    ])
    insert("validation_policy", [(
        minor(policy.line_price_tolerance),
        minor(policy.max_over_expected_pct),
        minor(policy.max_shortfall_pct),
        minor(policy.max_shortfall_amount),
        minor(policy.minimum_order_value),
    )])
    return con


def main() -> None:
    """Validate a passing and a failing order in SQL."""
    order = load_purchase_order(Path(__file__).with_name("synthetic_po.json"))
    first, second = order.lines
    cheaper = replace(
        order,
        po_number="DEMO-PO-0002",
        lines=(first, replace(second, source_price=Decimal("168.00"))),
    )
    con = load_validation_database(
        (order, cheaper), demo_reference_data(), "CUST-DEMO-01"
    )
    for view, key in (("line_validation", "po_number, line_no"),
                      ("order_validation", "po_number")):
        print(f"== {view} ==")
        con.sql(f"SELECT * FROM {view} ORDER BY {key}").show(max_width=200)


if __name__ == "__main__":
    main()
