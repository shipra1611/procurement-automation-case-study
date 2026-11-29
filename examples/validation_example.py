"""Synthetic purchase-order validation.

Independent demonstration code written for this case study. Thresholds, margins,
tax rates, products and identifiers are all fictional and deliberately differ
from any real business configuration.

Run from the repository root:

    python examples/validation_example.py
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from po_ingestion import (
    POLine,
    PriceBasis,
    PurchaseOrder,
    load_purchase_order,
    money,
)

HUNDRED = Decimal(100)
ZERO = Decimal(0)


class Status(str, Enum):
    """Outcome of a single check."""

    PASS = "PASS"
    FAIL = "FAIL"
    NOT_CHECKED = "NOT_CHECKED"  # the check lacked the data it needs


class Route(str, Enum):
    """Which notification a validated order belongs in."""

    READY = "READY"
    EXCEPTION = "EXCEPTION"


@dataclass(frozen=True)
class ValidationPolicy:
    """Fictional, configurable business thresholds."""

    line_price_tolerance: Decimal = Decimal("0.50")
    max_over_expected_pct: Decimal = Decimal("3")
    max_shortfall_pct: Decimal = Decimal("2")
    max_shortfall_amount: Decimal = Decimal("2500")
    minimum_order_value: Decimal = Decimal("3000")


@dataclass(frozen=True)
class SkuMapping:
    """A dated channel-SKU mapping row."""

    channel: str
    channel_sku: str
    internal_sku: str
    margin_pct: Decimal
    tax_rate_pct: Decimal
    valid_from: date
    valid_to: date | None = None
    preferred: bool = False

    def covers(self, day: date) -> bool:
        """Whether the mapping is valid on the given date."""
        return self.valid_from <= day and (
            self.valid_to is None or day <= self.valid_to
        )


@dataclass(frozen=True)
class ReferenceData:
    """Reference inputs the checks depend on."""

    mappings: Sequence[SkuMapping]
    master_mrp: Mapping[str, Decimal]
    zone_rows: Sequence[tuple[str, str]]  # (location, zone)
    warehouse_by_zone: Mapping[str, str]
    registration_by_zone: Mapping[str, str]


@dataclass(frozen=True)
class PricedLine:
    """A line after mapping, pricing and expected-price calculation."""

    source: POLine
    mapping: SkuMapping | None
    unit_cost: Decimal | None
    landing_price: Decimal | None
    line_value: Decimal | None
    expected_price: Decimal | None


@dataclass(frozen=True)
class LineResult:
    """Per-line check outcomes."""

    line: PricedLine
    mapped: bool
    mrp_status: Status
    price_status: Status


@dataclass(frozen=True)
class ValidationReport:
    """Everything an approver needs to see about one order."""

    po_number: str
    lines: tuple[LineResult, ...]
    tax_registration_status: Status
    tolerance_status: Status
    mov_status: Status
    order_value: Decimal
    zone: str | None
    warehouse: str | None
    customer_id: str | None
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def route(self) -> Route:
        """Any recorded reason sends the whole order to the exception queue."""
        return Route.EXCEPTION if self.reasons else Route.READY


def resolve_mapping(
    mappings: Iterable[SkuMapping], channel: str, channel_sku: str, po_date: date
) -> SkuMapping | None:
    """Pick the mapping in force on the PO date.

    Validity is filtered first, then a preferred row beats a plain row, then the
    newest ``valid_from`` wins. Filtering first means a future-dated row cannot
    hide the row that applied when the order was raised.
    """
    candidates = [
        m
        for m in mappings
        if m.channel == channel and m.channel_sku == channel_sku and m.covers(po_date)
    ]
    return max(candidates, key=lambda m: (m.preferred, m.valid_from), default=None)


def expected_landing_price(mrp: Decimal | None, margin_pct: Decimal) -> Decimal | None:
    """Expected tax-inclusive unit price: MRP less the agreed margin."""
    if mrp is None:
        return None
    return money(mrp * (HUNDRED - margin_pct) / HUNDRED)


def price_line(
    line: POLine, order: PurchaseOrder, reference: ReferenceData
) -> PricedLine:
    """Derive pre-tax cost, landing price, value and expected price for a line."""
    mapping = resolve_mapping(
        reference.mappings, order.channel, line.channel_sku, order.po_date
    )
    if mapping is None:
        # Without a mapping the tax rate is unknown, so nothing is invented.
        return PricedLine(line, None, None, None, None, None)

    tax_factor = (HUNDRED + mapping.tax_rate_pct) / HUNDRED
    if order.price_basis is PriceBasis.TAX_INCLUSIVE:
        unit_cost = money(line.source_price / tax_factor)
    else:
        unit_cost = money(line.source_price)

    return PricedLine(
        source=line,
        mapping=mapping,
        unit_cost=unit_cost,
        landing_price=money(unit_cost * tax_factor),
        line_value=money(line.quantity * unit_cost * tax_factor),
        expected_price=expected_landing_price(
            reference.master_mrp.get(mapping.internal_sku), mapping.margin_pct
        ),
    )


def check_mrp(po_mrp: Decimal | None, master_mrp: Decimal | None) -> Status:
    """Compare the MRP printed on the PO with the product master.

    A blank PO MRP cannot be checked. A PO MRP that differs from the master,
    including when the master has no value, fails.
    """
    if po_mrp is None:
        return Status.NOT_CHECKED
    return Status.PASS if po_mrp == master_mrp else Status.FAIL


def check_po_tolerance(
    lines: Iterable[PricedLine], policy: ValidationPolicy
) -> Status:
    """Judge the order-level gap between actual and expected totals.

    Only non-excess lines with both prices take part. The limits are asymmetric:
    a shortfall must satisfy a percentage limit and an absolute cap.
    """
    actual = expected = ZERO
    for line in lines:
        if (
            line.source.is_excess
            or line.expected_price is None
            or line.landing_price is None
        ):
            continue
        actual += line.landing_price * line.source.quantity
        expected += line.expected_price * line.source.quantity

    if expected == ZERO:
        return Status.NOT_CHECKED
    gap = actual - expected
    if gap >= ZERO:
        within = gap * HUNDRED <= policy.max_over_expected_pct * expected
    else:
        within = (
            -gap * HUNDRED <= policy.max_shortfall_pct * expected
            and -gap <= policy.max_shortfall_amount
        )
    return Status.PASS if within else Status.FAIL


def check_line_price(
    line: PricedLine, tolerance_status: Status, policy: ValidationPolicy
) -> Status:
    """Check one unit price, allowing a passing order total to absorb rounding."""
    if line.source.is_excess:
        return Status.PASS
    if line.expected_price is None or line.landing_price is None:
        return Status.NOT_CHECKED
    if abs(line.landing_price - line.expected_price) <= policy.line_price_tolerance:
        return Status.PASS
    return Status.PASS if tolerance_status is Status.PASS else Status.FAIL


def check_tax_registration(on_po: str | None, expected: str | None) -> Status:
    """Cross-check the tax registration printed on the PO with the zone record."""
    if not on_po or not expected:
        return Status.NOT_CHECKED
    return Status.PASS if on_po == expected else Status.FAIL


def check_minimum_order_value(total: Decimal, policy: ValidationPolicy) -> Status:
    """Fail orders below the minimum order value."""
    return Status.PASS if total >= policy.minimum_order_value else Status.FAIL


def resolve_zone(location: str, zone_rows: Iterable[tuple[str, str]]) -> str | None:
    """Return a zone only when the directory gives exactly one for the location."""
    zones = {zone.upper() for name, zone in zone_rows if name.upper() == location.upper()}
    return zones.pop() if len(zones) == 1 else None


def validate_purchase_order(
    order: PurchaseOrder,
    reference: ReferenceData,
    customer_id: str | None,
    policy: ValidationPolicy = ValidationPolicy(),
) -> ValidationReport:
    """Run every check and collect the reasons an order needs attention."""
    priced = tuple(price_line(line, order, reference) for line in order.lines)
    tolerance = check_po_tolerance(priced, policy)
    results = tuple(
        LineResult(
            line=item,
            mapped=item.mapping is not None,
            mrp_status=(
                Status.NOT_CHECKED
                if item.mapping is None
                else check_mrp(
                    item.source.mrp,
                    reference.master_mrp.get(item.mapping.internal_sku),
                )
            ),
            price_status=check_line_price(item, tolerance, policy),
        )
        for item in priced
    )
    order_value = sum(
        (p.line_value for p in priced if p.line_value is not None and not p.source.is_excess),
        ZERO,
    )
    zone = resolve_zone(order.ship_to, reference.zone_rows)
    warehouse = reference.warehouse_by_zone.get(zone) if zone else None
    registration = check_tax_registration(
        order.tax_registration_on_po,
        reference.registration_by_zone.get(zone) if zone else None,
    )
    mov = check_minimum_order_value(order_value, policy)

    reasons: list[str] = []
    for result in results:
        sku = result.line.source.channel_sku
        if not result.mapped:
            reasons.append(f"{sku}: SKU mapping missing for the PO date")
        if result.mrp_status is Status.FAIL:
            reasons.append(f"{sku}: MRP differs from the product master")
        if result.price_status is Status.FAIL:
            reasons.append(f"{sku}: unit price outside tolerance")
    if tolerance is Status.FAIL:
        reasons.append("order total outside price tolerance")
    if registration is Status.FAIL:
        reasons.append("tax registration on the PO does not match the zone")
    if mov is Status.FAIL:
        reasons.append("order value below minimum")
    if warehouse is None:
        reasons.append(f"no unambiguous warehouse for location {order.ship_to}")
    if not customer_id:
        reasons.append("customer not resolved")

    return ValidationReport(
        po_number=order.po_number,
        lines=results,
        tax_registration_status=registration,
        tolerance_status=tolerance,
        mov_status=mov,
        order_value=order_value,
        zone=zone,
        warehouse=warehouse,
        customer_id=customer_id,
        reasons=tuple(reasons),
    )


def demo_reference_data() -> ReferenceData:
    """Fictional reference data matching ``synthetic_po.json``."""
    start = date(2030, 1, 1)
    return ReferenceData(
        mappings=(
            SkuMapping("MARKETPLACE-A", "MKA-1001", "SKU-DEMO-001",
                       Decimal("25"), Decimal("12"), start),
            SkuMapping("MARKETPLACE-A", "MKA-1002", "SKU-DEMO-002",
                       Decimal("40"), Decimal("12"), start),
        ),
        master_mrp={
            "SKU-DEMO-001": Decimal("500.00"),
            "SKU-DEMO-002": Decimal("300.00"),
        },
        zone_rows=(("DEMO-HUB-N1", "North"), ("DEMO-HUB-S1", "South")),
        warehouse_by_zone={"NORTH": "Warehouse North", "SOUTH": "Warehouse South"},
        registration_by_zone={"NORTH": "DEMO-REG-NORTH", "SOUTH": "DEMO-REG-SOUTH"},
    )


def format_report(report: ValidationReport) -> str:
    """Render a report as plain text."""
    rows = [f"PO {report.po_number}  ->  {report.route.value}"]
    for result in report.lines:
        line = result.line
        rows.append(
            f"  {line.source.channel_sku}: qty={line.source.quantity} "
            f"landing={line.landing_price} expected={line.expected_price} "
            f"mrp={result.mrp_status.value} price={result.price_status.value}"
        )
    rows.append(
        f"  value={report.order_value} tolerance={report.tolerance_status.value} "
        f"mov={report.mov_status.value} "
        f"tax_registration={report.tax_registration_status.value}"
    )
    rows.append(f"  warehouse={report.warehouse} customer={report.customer_id}")
    rows.extend(f"  reason: {reason}" for reason in report.reasons)
    return "\n".join(rows)


def main() -> None:
    """Validate the sample order and three altered copies of it."""
    order = load_purchase_order(Path(__file__).with_name("synthetic_po.json"))
    reference = demo_reference_data()
    first, second = order.lines

    scenarios = {
        "Clean order (rounding-size gap absorbed)": order,
        "Price below tolerance": replace(
            order, lines=(first, replace(second, source_price=Decimal("168.00")))
        ),
        "MRP mismatch": replace(
            order, lines=(replace(first, mrp=Decimal("450.00")), second)
        ),
        "Missing SKU mapping": replace(
            order, lines=(first, replace(second, channel_sku="MKA-9999"))
        ),
    }
    for title, scenario in scenarios.items():
        print(f"== {title} ==")
        print(format_report(validate_purchase_order(scenario, reference, "CUST-DEMO-01")))
        print()


if __name__ == "__main__":
    main()
