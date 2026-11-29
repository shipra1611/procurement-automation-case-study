"""Tests for synthetic ingestion and validation."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from po_ingestion import IngestionError, ingest_purchase_order, load_purchase_order
from validation_example import (
    Route,
    SkuMapping,
    Status,
    ValidationPolicy,
    check_minimum_order_value,
    check_mrp,
    check_po_tolerance,
    check_tax_registration,
    demo_reference_data,
    expected_landing_price,
    price_line,
    resolve_mapping,
    resolve_zone,
    validate_purchase_order,
)

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "synthetic_po.json"
CUSTOMER = "CUST-DEMO-01"


@pytest.fixture
def order():
    return load_purchase_order(SAMPLE)


@pytest.fixture
def reference():
    return demo_reference_data()


def with_second_line(order, **changes):
    first, second = order.lines
    return replace(order, lines=(first, replace(second, **changes)))


def test_ingestion_normalises_identifiers_and_types(order):
    assert order.po_number == "DEMO-PO-0001"
    assert order.channel == "MARKETPLACE-A"
    assert order.lines[0].quantity == 40
    assert order.lines[0].channel_sku == "MKA-1001"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"channel": "unknown", "po_number": "X", "lines": []},
        {
            "channel": "marketplace-a",
            "po_number": "X",
            "po_date": "2030-01-01",
            "ship_to": "A",
            "lines": [{"channel_sku": "S", "quantity": "1.5", "unit_price": "1"}],
        },
    ],
)
def test_ingestion_rejects_bad_payloads(payload):
    with pytest.raises(IngestionError):
        ingest_purchase_order(payload)


def test_successful_validation(order, reference):
    report = validate_purchase_order(order, reference, CUSTOMER)
    assert report.route is Route.READY
    # Value is rounded from the pre-tax cost, so it can differ by a few
    # hundredths from quantity x rounded landing price (25,740.00).
    assert report.order_value == Decimal("25739.84")
    assert report.warehouse == "Warehouse North"
    assert report.tolerance_status is Status.PASS
    # The second line is 1.00 short of expected, but the order total absorbs it.
    assert [r.price_status for r in report.lines] == [Status.PASS, Status.PASS]


def test_tax_inclusive_price_is_split_into_cost_and_tax(order, reference):
    line = price_line(order.lines[0], order, reference)
    assert line.unit_cost == Decimal("334.82")
    assert line.landing_price == Decimal("375.00")


def test_tax_exclusive_channel_adds_tax_once(order, reference):
    mapping = SkuMapping(
        "MARKETPLACE-B", "MKA-1001", "SKU-DEMO-001",
        Decimal("25"), Decimal("12"), date(2030, 1, 1),
    )
    other = replace(order, channel="MARKETPLACE-B")
    line = price_line(
        replace(order.lines[0], source_price=Decimal("334.82")),
        other,
        replace(reference, mappings=(mapping,)),
    )
    assert line.landing_price == Decimal("375.00")


def test_failed_price_validation(order, reference):
    report = validate_purchase_order(
        with_second_line(order, source_price=Decimal("168.00")), reference, CUSTOMER
    )
    assert report.route is Route.EXCEPTION
    assert report.tolerance_status is Status.FAIL
    assert report.lines[0].price_status is Status.PASS
    assert report.lines[1].price_status is Status.FAIL


def test_mrp_semantics():
    assert check_mrp(Decimal("500"), Decimal("500.00")) is Status.PASS
    assert check_mrp(Decimal("450"), Decimal("500")) is Status.FAIL
    assert check_mrp(Decimal("450"), None) is Status.FAIL
    assert check_mrp(None, Decimal("500")) is Status.NOT_CHECKED


def test_margin_based_expected_price():
    assert expected_landing_price(Decimal("300"), Decimal("40")) == Decimal("180.00")
    assert expected_landing_price(None, Decimal("40")) is None


def test_tax_registration():
    assert check_tax_registration("A", "A") is Status.PASS
    assert check_tax_registration("A", "B") is Status.FAIL
    assert check_tax_registration(None, "B") is Status.NOT_CHECKED


@pytest.mark.parametrize(
    "total, expected", [("2999.99", Status.FAIL), ("3000.00", Status.PASS)]
)
def test_minimum_order_value_boundary(total, expected):
    assert check_minimum_order_value(Decimal(total), ValidationPolicy()) is expected


@pytest.mark.parametrize(
    "landing, expected",
    [
        ("103.00", Status.PASS),  # exactly at the over-expected limit
        ("103.01", Status.FAIL),
        ("98.00", Status.PASS),  # exactly at the shortfall limit
        ("97.99", Status.FAIL),
    ],
)
def test_po_tolerance_is_asymmetric(order, reference, landing, expected):
    base = price_line(order.lines[0], order, reference)
    line = replace(base, landing_price=Decimal(landing), expected_price=Decimal("100"))
    assert check_po_tolerance([line], ValidationPolicy()) is expected


def test_shortfall_must_also_respect_absolute_cap(order, reference):
    base = price_line(order.lines[0], order, reference)
    large = replace(
        base,
        source=replace(base.source, quantity=4_000),
        landing_price=Decimal("99"),
        expected_price=Decimal("100"),
    )
    # Only 1% short, but 4,000 in absolute terms.
    assert check_po_tolerance([large], ValidationPolicy()) is Status.FAIL


def test_excess_line_is_left_out_of_totals(order, reference):
    report = validate_purchase_order(
        with_second_line(order, is_excess=True), reference, CUSTOMER
    )
    assert report.order_value == Decimal("14999.94")
    assert report.lines[1].price_status is Status.PASS


def test_missing_sku_mapping(order, reference):
    report = validate_purchase_order(
        with_second_line(order, channel_sku="MKA-9999"), reference, CUSTOMER
    )
    missing = report.lines[1]
    assert not missing.mapped
    assert missing.price_status is Status.NOT_CHECKED
    assert missing.mrp_status is Status.NOT_CHECKED
    assert report.route is Route.EXCEPTION
    assert any("SKU mapping missing" in reason for reason in report.reasons)


def test_mapping_respects_validity_window(reference):
    old = reference.mappings[0]
    future = replace(old, internal_sku="SKU-NEW", valid_from=date(2031, 1, 1))
    picked = resolve_mapping(
        (old, future), "MARKETPLACE-A", "MKA-1001", date(2030, 6, 1)
    )
    assert picked == old
    assert resolve_mapping((future,), "MARKETPLACE-A", "MKA-1001", date(2030, 6, 1)) is None


def test_conflicting_zone_rows_give_no_zone():
    rows = [("HUB", "North"), ("HUB", "South")]
    assert resolve_zone("HUB", rows) is None
    assert resolve_zone("OTHER", rows) is None


def test_unresolved_location_and_customer_route_to_exception(order, reference):
    report = validate_purchase_order(
        replace(order, ship_to="UNKNOWN-HUB"), reference, None
    )
    assert report.route is Route.EXCEPTION
    assert report.warehouse is None
    assert "customer not resolved" in report.reasons
    assert report.tax_registration_status is Status.NOT_CHECKED
