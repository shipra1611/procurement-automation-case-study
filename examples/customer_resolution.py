"""Synthetic customer and location resolution with fallbacks, in shadow mode.

Independent, simplified demonstration written for this case study. The rule set
and thresholds are generic and fictional; they are not a copy of any production
matcher. Results are only recorded and compared, never applied to a live order.

Run from the repository root:

    python examples/customer_resolution.py
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import Sequence


class Rule(str, Enum):
    """Which rule produced an answer."""

    HISTORY_SITE = "HISTORY_SITE"
    HISTORY_LOCATION_POSTAL = "HISTORY_LOCATION_POSTAL"
    HISTORY_LOCATION = "HISTORY_LOCATION"
    ADDRESS = "ADDRESS"
    DIRECTORY = "DIRECTORY"
    HELD = "HELD"


@dataclass(frozen=True)
class Customer:
    """A fictional customer record."""

    customer_id: str
    postal_code: str
    tax_id: str
    address: str


@dataclass(frozen=True)
class PastOrder:
    """An earlier order and the customer that people actually chose."""

    channel: str
    site_code: str | None
    location_key: str
    postal_code: str | None
    customer_id: str
    ordered_on: date


@dataclass(frozen=True)
class OrderLocation:
    """The location facts available on a new order."""

    po_number: str
    channel: str
    po_date: date
    location_key: str
    site_code: str | None = None
    postal_code: str | None = None
    buyer_tax_id: str | None = None
    address: str | None = None


@dataclass(frozen=True)
class ResolverPolicy:
    """Fictional tuning values."""

    recent_orders: int = 4
    window_days: int = 60
    minimum_share: float = 0.7
    minimum_orders: int = 2
    channels_without_address_matching: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Resolution:
    """An explainable answer, or a held order with the reason."""

    po_number: str
    customer_id: str | None
    rule: Rule
    reason: str
    directory_disagrees: bool = False


_NOISE = frozenset({"ROAD", "STREET", "PLOT", "NO", "THE", "NEAR", "BUILDING"})


def _tokens(text: str | None) -> frozenset[str]:
    return frozenset(re.findall(r"[A-Z0-9]+", (text or "").upper())) - _NOISE


class CustomerResolver:
    """Resolve a customer from history, then address evidence, then a directory."""

    def __init__(
        self,
        customers: Sequence[Customer],
        history: Sequence[PastOrder],
        directory: dict[tuple[str, str], str],
        policy: ResolverPolicy = ResolverPolicy(),
    ) -> None:
        self._customers = {c.customer_id: c for c in customers}
        self._history = tuple(history)
        self._directory = dict(directory)
        self._policy = policy

    def resolve(self, order: OrderLocation) -> Resolution:
        """Apply the rules in order and return the first confident answer."""
        directory_id = self._directory.get((order.channel, order.location_key))
        found = self._from_history(order) or self._from_address(order)
        if found:
            customer_id, rule, reason = found
            disagrees = directory_id is not None and directory_id != customer_id
            return Resolution(order.po_number, customer_id, rule, reason, disagrees)
        if directory_id is not None:
            return Resolution(
                order.po_number, directory_id, Rule.DIRECTORY,
                "no history or address match; used the manual directory",
            )
        return Resolution(
            order.po_number, None, Rule.HELD, "no rule could answer; needs a person"
        )

    def _earlier(self, order: OrderLocation) -> list[PastOrder]:
        """Orders strictly before this one, inside the window, newest first."""
        oldest = order.po_date - timedelta(days=self._policy.window_days)
        rows = [
            p
            for p in self._history
            if p.channel == order.channel and oldest <= p.ordered_on < order.po_date
        ]
        return sorted(rows, key=lambda p: p.ordered_on, reverse=True)

    def _majority(self, rows: Sequence[PastOrder]) -> tuple[str, int, int] | None:
        recent = rows[: self._policy.recent_orders]
        if len(recent) < self._policy.minimum_orders:
            return None
        ranked = Counter(p.customer_id for p in recent).most_common(2)
        customer_id, count = ranked[0]
        tied = len(ranked) > 1 and ranked[1][1] == count
        if tied or count / len(recent) < self._policy.minimum_share:
            return None
        return customer_id, count, len(recent)

    def _from_history(self, order: OrderLocation) -> tuple[str, Rule, str] | None:
        earlier = self._earlier(order)
        groups: list[tuple[Rule, list[PastOrder]]] = []
        if order.site_code:
            groups.append(
                (Rule.HISTORY_SITE, [p for p in earlier if p.site_code == order.site_code])
            )
        same_key = [p for p in earlier if p.location_key == order.location_key]
        if order.postal_code:
            groups.append(
                (
                    Rule.HISTORY_LOCATION_POSTAL,
                    [p for p in same_key if p.postal_code == order.postal_code],
                )
            )
        groups.append((Rule.HISTORY_LOCATION, same_key))

        for rule, rows in groups:
            best = self._majority(rows)
            if best is None:
                continue
            customer_id, count, total = best
            if rule is Rule.HISTORY_LOCATION and self._postal_conflict(order, customer_id):
                continue
            return customer_id, rule, f"{count} of the last {total} matching orders"
        return None

    def _postal_conflict(self, order: OrderLocation, customer_id: str) -> bool:
        customer = self._customers.get(customer_id)
        return bool(
            order.postal_code and customer and customer.postal_code != order.postal_code
        )

    def _from_address(self, order: OrderLocation) -> tuple[str, Rule, str] | None:
        if order.channel in self._policy.channels_without_address_matching:
            return None
        if not order.postal_code:
            return None
        matches = [
            c for c in self._customers.values() if c.postal_code == order.postal_code
        ]
        evidence = ["postal code"]
        by_tax = [c for c in matches if c.tax_id == order.buyer_tax_id]
        if by_tax:
            matches, evidence = by_tax, evidence + ["tax ID"]
        words = _tokens(order.address)
        by_street = [c for c in matches if words & _tokens(c.address)]
        if by_street:
            matches, evidence = by_street, evidence + ["street words"]
        # A postal code alone is too weak, and several matches are ambiguous.
        if len(matches) != 1 or len(evidence) < 2:
            return None
        return matches[0].customer_id, Rule.ADDRESS, "matched on " + " + ".join(evidence)


@dataclass
class ShadowLog:
    """Compare resolver answers with what happened, without changing anything."""

    rows: list[tuple[Resolution, str]] = field(default_factory=list)

    def record(self, resolution: Resolution, live_customer_id: str) -> None:
        """Store an answer next to the customer the live process used."""
        self.rows.append((resolution, live_customer_id))

    def scorecard(self) -> dict[str, int]:
        """Count agreements, differences and held orders."""
        card = {"same": 0, "different": 0, "held": 0}
        for resolution, live in self.rows:
            if resolution.customer_id is None:
                card["held"] += 1
            elif resolution.customer_id == live:
                card["same"] += 1
            else:
                card["different"] += 1
        return card


def demo_resolver() -> CustomerResolver:
    """A resolver loaded with fictional records."""
    customers = (
        Customer("CUST-01", "000111", "DEMO-TAX-1", "12 Maple Industrial Park"),
        Customer("CUST-02", "000222", "DEMO-TAX-2", "4 Harbor Logistics Estate"),
        Customer("CUST-03", "000333", "DEMO-TAX-3", "7 Juniper Warehouse Lane"),
        Customer("CUST-90", "000999", "DEMO-TAX-9", "1 Generic Head Office"),
    )
    history = tuple(
        PastOrder("MARKETPLACE-A", "SITE-1", "LOC-ALPHA", "000111", "CUST-01", date(2030, 1, d))
        for d in (2, 5, 9)
    )
    directory = {
        ("MARKETPLACE-A", "LOC-ALPHA"): "CUST-90",
        ("MARKETPLACE-A", "LOC-GAMMA"): "CUST-90",
    }
    return CustomerResolver(customers, history, directory)


def main() -> None:
    """Resolve four orders, each exercising a different fallback."""
    resolver = demo_resolver()
    day = date(2030, 1, 15)
    orders = (
        (OrderLocation("DEMO-PO-0101", "MARKETPLACE-A", day, "LOC-ALPHA",
                       site_code="SITE-1", postal_code="000111"), "CUST-01"),
        (OrderLocation("DEMO-PO-0102", "MARKETPLACE-A", day, "LOC-BETA",
                       postal_code="000222", buyer_tax_id="DEMO-TAX-2",
                       address="Harbor Estate, Unit 4"), "CUST-02"),
        (OrderLocation("DEMO-PO-0103", "MARKETPLACE-A", day, "LOC-GAMMA"), "CUST-03"),
        (OrderLocation("DEMO-PO-0104", "MARKETPLACE-A", day, "LOC-DELTA"), "CUST-02"),
    )
    shadow = ShadowLog()
    for order, live_customer in orders:
        answer = resolver.resolve(order)
        shadow.record(answer, live_customer)
        note = " [directory disagrees]" if answer.directory_disagrees else ""
        print(
            f"{answer.po_number}: {answer.customer_id} via {answer.rule.value} "
            f"- {answer.reason}{note}"
        )
    print("shadow scorecard:", shadow.scorecard())


if __name__ == "__main__":
    main()
