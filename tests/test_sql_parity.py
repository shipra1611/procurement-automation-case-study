"""The SQL views and the Python engine must agree on the same orders."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from po_ingestion import CHANNEL_PRICE_BASIS, POLine, PurchaseOrder
from sql_demo import load_validation_database, minor
from validation_example import (
    ReferenceData,
    SkuMapping,
    ValidationPolicy,
    demo_reference_data,
    resolve_mapping,
    validate_purchase_order,
)

START = date(2030, 1, 1)


def cents(low: int, high: int, rng: random.Random) -> Decimal:
    return Decimal(rng.randint(low, high)) / 100


def random_case(seed: int) -> tuple[list[PurchaseOrder], ReferenceData]:
    """Random orders that reach pass, fail, unchecked and boundary branches."""
    rng = random.Random(seed)
    base = demo_reference_data()
    mappings: list[SkuMapping] = []
    master: dict[str, Decimal] = {}
    for channel in CHANNEL_PRICE_BASIS:
        for sku in range(6):
            # Distinct start dates keep the ranking free of ties.
            for offset in rng.sample(range(0, 60), rng.randint(1, 3)):
                internal = f"SKU-{channel}-{sku}-{offset}"
                start = START + timedelta(days=offset)
                mappings.append(SkuMapping(
                    channel, f"S{sku}", internal,
                    Decimal(rng.randint(10, 60)), Decimal(rng.choice((0, 5, 12, 28))),
                    start,
                    rng.choice((None, start + timedelta(days=rng.randint(0, 40)))),
                    rng.random() < 0.3,
                ))
                if rng.random() < 0.9:
                    master[internal] = cents(5_000, 90_000, rng)
    reference = ReferenceData(
        mappings=tuple(mappings),
        master_mrp=master,
        zone_rows=base.zone_rows + (("DEMO-HUB-X", "North"), ("DEMO-HUB-X", "South")),
        warehouse_by_zone=base.warehouse_by_zone,
        registration_by_zone=base.registration_by_zone,
    )

    def near_expected(mapping: SkuMapping, channel: str, spread: int) -> Decimal:
        target = master[mapping.internal_sku] * (100 - mapping.margin_pct) / 100
        if channel == "MARKETPLACE-B":
            target = target * 100 / (100 + mapping.tax_rate_pct)
        price = target + cents(-spread, spread, rng)
        return max(Decimal("0.01"), price.quantize(Decimal("0.01")))

    def any_line(channel: str, day: date) -> POLine:
        sku = f"S{rng.randint(0, 7)}"  # S6 and S7 are never mapped
        mapping = resolve_mapping(mappings, channel, sku, day)
        mrp = master.get(mapping.internal_sku) if mapping else None
        price = cents(1_000, 60_000, rng)
        if mrp and rng.random() < 0.7:
            price = near_expected(mapping, channel, 600)
        return POLine(
            sku, rng.randint(1, 80),
            rng.choice((mrp, mrp, None, cents(5_000, 90_000, rng))),
            price, rng.random() < 0.1,
        )

    orders = []
    for number in range(60):
        channel = rng.choice(list(CHANNEL_PRICE_BASIS))
        day = START + timedelta(days=rng.randint(0, 90))
        priced = [
            m for m in (resolve_mapping(mappings, channel, f"S{i}", day) for i in range(6))
            if m and m.internal_sku in master
        ]
        if priced and rng.random() < 0.4:
            # A well-formed order, so the READY route is exercised too.
            lines = [
                POLine(m.channel_sku, rng.randint(40, 80), master[m.internal_sku],
                       near_expected(m, channel, 40))
                for m in rng.choices(priced, k=rng.randint(1, 4))
            ]
            ship_to, registration = rng.choice((
                ("DEMO-HUB-N1", "DEMO-REG-NORTH"), ("DEMO-HUB-S1", "DEMO-REG-SOUTH"),
            ))
        else:
            lines = [any_line(channel, day) for _ in range(rng.randint(1, 5))]
            ship_to = rng.choice(("DEMO-HUB-N1", "DEMO-HUB-S1", "DEMO-HUB-X", "UNKNOWN"))
            registration = rng.choice(("DEMO-REG-NORTH", "DEMO-REG-SOUTH", None))
        orders.append(PurchaseOrder(
            channel, f"DEMO-{seed}-{number}", day, ship_to, registration, tuple(lines),
        ))
    return orders, reference


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("customer", ["CUST-DEMO-01", None])
def test_sql_matches_python(seed, customer):
    orders, reference = random_case(seed)
    policy = ValidationPolicy()
    con = load_validation_database(orders, reference, customer, policy)
    order_rows = {
        row[0]: row[1:]
        for row in con.execute(
            "SELECT po_number, order_value_minor, tolerance_status, mov_status,"
            " registration_status, warehouse, route FROM order_validation"
        ).fetchall()
    }
    line_rows = {
        (row[0], row[1]): row[2:]
        for row in con.execute(
            "SELECT po_number, line_no, mapping_status, mrp_status, price_status,"
            " landing_minor, expected_minor FROM line_validation"
        ).fetchall()
    }
    assert len(order_rows) == len(orders)
    assert len(line_rows) == sum(len(o.lines) for o in orders)

    for order in orders:
        report = validate_purchase_order(order, reference, customer, policy)
        assert order_rows[order.po_number] == (
            minor(report.order_value),
            report.tolerance_status.value,
            report.mov_status.value,
            report.tax_registration_status.value,
            report.warehouse,
            report.route.value,
        ), order
        for number, result in enumerate(report.lines, start=1):
            assert line_rows[(order.po_number, number)] == (
                "MAPPED" if result.mapped else "NOT_MAPPED",
                result.mrp_status.value,
                result.price_status.value,
                minor(result.line.landing_price),
                minor(result.line.expected_price),
            ), (order, number)


@pytest.mark.parametrize(
    ("price", "quantity", "line_status", "tolerance"),
    [
        ("100.50", 1, "PASS", "PASS"),      # at the line tolerance
        ("100.51", 1, "PASS", "PASS"),      # rescued by the order tolerance
        ("103.00", 1, "PASS", "PASS"),      # at the upper order limit
        ("103.01", 1, "FAIL", "FAIL"),
        ("98.00", 1, "PASS", "PASS"),       # at the shortfall percentage
        ("97.99", 1, "FAIL", "FAIL"),
        ("98.75", 2000, "PASS", "PASS"),    # at the shortfall amount cap
        ("98.74", 2000, "FAIL", "FAIL"),    # inside the percentage, over the cap
    ],
)
def test_boundaries_agree(price, quantity, line_status, tolerance):
    hundred = Decimal("100.00")
    reference = ReferenceData(
        mappings=(SkuMapping("MARKETPLACE-A", "S0", "SKU-EDGE", Decimal(0),
                             Decimal(0), START),),
        master_mrp={"SKU-EDGE": hundred},
        zone_rows=(),
        warehouse_by_zone={},
        registration_by_zone={},
    )
    order = PurchaseOrder(
        "MARKETPLACE-A", "DEMO-EDGE", START, "UNKNOWN", None,
        (POLine("S0", quantity, hundred, Decimal(price)),),
    )
    report = validate_purchase_order(order, reference, None, ValidationPolicy())
    assert (report.lines[0].price_status.value, report.tolerance_status.value) == (
        line_status, tolerance,
    )
    con = load_validation_database((order,), reference, None)
    assert con.execute(
        "SELECT l.price_status, o.tolerance_status FROM line_validation AS l"
        " JOIN order_validation AS o USING (po_number)"
    ).fetchone() == (line_status, tolerance)
