"""Synthetic purchase-order ingestion and normalisation.

Independent demonstration code written for this case study. It is not, and is
not derived line by line from, any production implementation. All channels,
identifiers and values are fictional.

The idea being demonstrated: every channel describes price in its own way, so
the meaning of a source price is explicit per-channel configuration.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import Any, Mapping

CENT = Decimal("0.01")


class PriceBasis(str, Enum):
    """How a channel's source unit price relates to tax."""

    TAX_INCLUSIVE = "TAX_INCLUSIVE"
    TAX_EXCLUSIVE = "TAX_EXCLUSIVE"


# Fictional channel profiles.
CHANNEL_PRICE_BASIS: Mapping[str, PriceBasis] = {
    "MARKETPLACE-A": PriceBasis.TAX_INCLUSIVE,
    "MARKETPLACE-B": PriceBasis.TAX_EXCLUSIVE,
}


class IngestionError(ValueError):
    """Raised when a payload cannot be normalised safely."""


@dataclass(frozen=True)
class POLine:
    """One normalised purchase-order line."""

    channel_sku: str
    quantity: int
    mrp: Decimal | None
    source_price: Decimal
    is_excess: bool = False


@dataclass(frozen=True)
class PurchaseOrder:
    """A normalised purchase order, independent of the channel's file format."""

    channel: str
    po_number: str
    po_date: date
    ship_to: str
    tax_registration_on_po: str | None
    lines: tuple[POLine, ...]

    @property
    def price_basis(self) -> PriceBasis:
        """Price semantics configured for this order's channel."""
        return CHANNEL_PRICE_BASIS[self.channel]


def money(value: Decimal) -> Decimal:
    """Round a monetary value to two decimals, halves away from zero."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def normalise_identifier(raw: str) -> str:
    """Upper-case an identifier and remove padding and non-breaking spaces."""
    return raw.replace(" ", "").strip().upper()


def _decimal(raw: Any, field: str) -> Decimal:
    try:
        value = Decimal(str(raw))
    except InvalidOperation as exc:
        raise IngestionError(f"{field} is not a number: {raw!r}") from exc
    if not value.is_finite() or value < 0:
        raise IngestionError(f"{field} must be a non-negative number: {raw!r}")
    return value


def _line(raw: Mapping[str, Any]) -> POLine:
    quantity = _decimal(raw["quantity"], "quantity")
    if quantity <= 0 or quantity != quantity.to_integral_value():
        raise IngestionError(f"quantity must be a positive integer: {quantity}")
    mrp = raw.get("mrp")
    return POLine(
        channel_sku=normalise_identifier(str(raw["channel_sku"])),
        quantity=int(quantity),
        mrp=None if mrp in (None, "") else _decimal(mrp, "mrp"),
        source_price=_decimal(raw["unit_price"], "unit_price"),
        is_excess=bool(raw.get("is_excess", False)),
    )


def ingest_purchase_order(payload: Mapping[str, Any]) -> PurchaseOrder:
    """Validate the shape of a raw payload and return a normalised order.

    Raises:
        IngestionError: if a required field is missing or malformed, or the
            channel has no configured price semantics.
    """
    try:
        channel = normalise_identifier(str(payload["channel"]))
        if channel not in CHANNEL_PRICE_BASIS:
            raise IngestionError(f"no price semantics configured for {channel}")
        po_number = normalise_identifier(str(payload["po_number"]))
        lines = tuple(_line(item) for item in payload["lines"])
        if not po_number or not lines:
            raise IngestionError("a PO needs a number and at least one line")
        registration = payload.get("tax_registration_on_po")
        return PurchaseOrder(
            channel=channel,
            po_number=po_number,
            po_date=date.fromisoformat(str(payload["po_date"])),
            ship_to=normalise_identifier(str(payload["ship_to"])),
            tax_registration_on_po=(
                normalise_identifier(str(registration)) if registration else None
            ),
            lines=lines,
        )
    except KeyError as exc:
        raise IngestionError(f"missing required field: {exc.args[0]}") from exc
    except IngestionError:
        raise
    except (TypeError, ValueError) as exc:
        raise IngestionError(f"malformed payload: {exc}") from exc


def load_purchase_order(path: Path) -> PurchaseOrder:
    """Read a JSON file and normalise it."""
    return ingest_purchase_order(json.loads(path.read_text(encoding="utf-8")))
