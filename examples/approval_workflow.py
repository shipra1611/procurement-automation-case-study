"""Synthetic human-in-the-loop approval workflow.

Independent demonstration code written for this case study. It uses an in-memory
store and a fake order gateway. It is deliberately stricter than a token-only
guard: it also refuses to punch the same purchase order twice through two
different tokens. See docs/08-human-in-the-loop-approval.md for which
behaviours are documented in the real system and which are design additions.

Run from the repository root:

    python examples/approval_workflow.py
"""

from __future__ import annotations

import secrets
import threading
from dataclasses import dataclass, replace
from enum import Enum
from typing import Protocol, Sequence


class State(str, Enum):
    """Lifecycle of one approval token."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"  # demo state: decision recorded, order not yet confirmed
    REJECTED = "REJECTED"
    PUNCHED = "PUNCHED"


ALLOWED_TRANSITIONS: dict[State, frozenset[State]] = {
    State.PENDING: frozenset({State.APPROVED, State.REJECTED}),
    State.APPROVED: frozenset({State.PUNCHED}),
    State.REJECTED: frozenset(),
    State.PUNCHED: frozenset(),
}


class ApprovalError(RuntimeError):
    """Base class for refused workflow actions."""


class UnknownTokenError(ApprovalError):
    """The token does not exist or was revoked."""


class InvalidTransitionError(ApprovalError):
    """The requested state change is not allowed."""


class DuplicateActionError(ApprovalError):
    """The action would repeat a decision or create a second order."""


@dataclass(frozen=True)
class ApprovalRecord:
    """Immutable snapshot of one token."""

    token: str
    po_number: str
    state: State = State.PENDING
    decided_by: str | None = None
    order_id: str | None = None


class OrderGateway(Protocol):
    """The part of an order-management API this workflow needs."""

    def find_order(self, po_number: str) -> str | None:
        """Return the ID of an existing live order for the PO, if any."""

    def create_order(self, po_number: str) -> str:
        """Create an order and return its ID."""


class InMemoryOrderGateway:
    """A fake gateway, able to simulate a response lost after order creation."""

    def __init__(self, lose_next_response: bool = False) -> None:
        self.orders: dict[str, str] = {}
        self.create_calls = 0
        self.lose_next_response = lose_next_response

    def find_order(self, po_number: str) -> str | None:
        return self.orders.get(po_number)

    def create_order(self, po_number: str) -> str:
        self.create_calls += 1
        order_id = f"ORDER-DEMO-{self.create_calls:04d}"
        self.orders[po_number] = order_id
        if self.lose_next_response:
            self.lose_next_response = False
            raise TimeoutError("order created, but the response never arrived")
        return order_id


class ApprovalWorkflow:
    """Issue tokens and move them through the approval lifecycle."""

    def __init__(self, gateway: OrderGateway) -> None:
        self._gateway = gateway
        self._records: dict[str, ApprovalRecord] = {}
        self._lock = threading.RLock()

    def get(self, token: str) -> ApprovalRecord:
        """Read a token without changing anything (the confirmation page)."""
        with self._lock:
            try:
                return self._records[token]
            except KeyError:
                raise UnknownTokenError("unknown or revoked token") from None

    def tokens_for(self, po_number: str) -> list[ApprovalRecord]:
        """All tokens issued for a purchase order."""
        with self._lock:
            return [r for r in self._records.values() if r.po_number == po_number]

    def issue(self, po_number: str, *, allow_additional: bool = False) -> ApprovalRecord:
        """Create a PENDING token.

        By default an order that already has a token is not issued another, so it
        cannot be notified twice. ``allow_additional`` exists to demonstrate why
        the order-level guard in :meth:`approve` is still needed.
        """
        with self._lock:
            if not allow_additional and self.tokens_for(po_number):
                raise DuplicateActionError(f"{po_number} already has a token")
            record = ApprovalRecord(secrets.token_urlsafe(24), po_number)
            self._records[record.token] = record
            return record

    def reissue(self, po_number: str) -> ApprovalRecord:
        """Revoke pending tokens, then issue a new one."""
        with self._lock:
            existing = self.tokens_for(po_number)
            if any(r.state is not State.PENDING for r in existing):
                raise DuplicateActionError(f"{po_number} already has a decision")
            for record in existing:
                del self._records[record.token]
            return self.issue(po_number)

    def _transition(self, token: str, target: State, **changes: str) -> ApprovalRecord:
        record = self.get(token)
        if target not in ALLOWED_TRANSITIONS[record.state]:
            if record.state in (State.PUNCHED, State.REJECTED):
                raise DuplicateActionError(
                    f"token already resolved ({record.state.value}); no action taken"
                )
            raise InvalidTransitionError(
                f"cannot move from {record.state.value} to {target.value}"
            )
        updated = replace(record, state=target, **changes)
        self._records[token] = updated
        return updated

    def approve(self, token: str, actor: str) -> ApprovalRecord:
        """Record an approval, unless the order is already approved or punched."""
        with self._lock:
            record = self.get(token)
            for other in self.tokens_for(record.po_number):
                if other.token != token and other.state in (State.APPROVED, State.PUNCHED):
                    raise DuplicateActionError(
                        f"{record.po_number} is already {other.state.value} "
                        "under another token"
                    )
            return self._transition(token, State.APPROVED, decided_by=actor)

    def reject(self, token: str, actor: str) -> ApprovalRecord:
        """Record a rejection. No order is ever created from this token."""
        with self._lock:
            return self._transition(token, State.REJECTED, decided_by=actor)

    def punch(self, token: str) -> ApprovalRecord:
        """Create the order for an APPROVED token.

        If the gateway call fails the token stays APPROVED. A retry first asks
        the gateway whether the order already exists, so a lost response does
        not produce a second order.
        """
        with self._lock:
            record = self.get(token)
            if record.state is not State.APPROVED:
                # Reuse the transition rules to produce the right error.
                return self._transition(token, State.PUNCHED)
            order_id = self._gateway.find_order(record.po_number)
            if order_id is None:
                order_id = self._gateway.create_order(record.po_number)
            return self._transition(token, State.PUNCHED, order_id=order_id)

    def punch_all(self, tokens: Sequence[str], actor: str) -> dict[str, str]:
        """Approve and punch each token independently and report every outcome."""
        outcomes: dict[str, str] = {}
        for token in tokens:
            try:
                self.approve(token, actor)
                outcomes[token] = self.punch(token).state.value
            except (ApprovalError, TimeoutError) as exc:
                outcomes[token] = f"FAILED: {exc}"
        return outcomes


def main() -> None:
    """Walk through approval, rejection, duplicates and a lost response."""
    gateway = InMemoryOrderGateway()
    flow = ApprovalWorkflow(gateway)

    first = flow.issue("DEMO-PO-0001")
    second_link = flow.issue("DEMO-PO-0001", allow_additional=True)
    print("issued    :", first.po_number, first.state.value)
    print("preview   :", flow.get(first.token).state.value, "(no side effects)")
    print("approved  :", flow.approve(first.token, "approver-1").state.value)
    punched = flow.punch(first.token)
    print("punched   :", punched.state.value, punched.order_id)

    for label, token in (("same link ", first.token), ("other link", second_link.token)):
        try:
            flow.approve(token, "approver-2")
        except DuplicateActionError as exc:
            print(f"{label}: refused - {exc}")

    rejected = flow.issue("DEMO-PO-0002")
    print("rejected  :", flow.reject(rejected.token, "approver-1").state.value)

    flaky = InMemoryOrderGateway(lose_next_response=True)
    retry_flow = ApprovalWorkflow(flaky)
    token = retry_flow.issue("DEMO-PO-0003").token
    retry_flow.approve(token, "approver-1")
    try:
        retry_flow.punch(token)
    except TimeoutError as exc:
        print(f"timeout   : {retry_flow.get(token).state.value} - {exc}")
    recovered = retry_flow.punch(token)
    print(
        f"retried   : {recovered.state.value} {recovered.order_id} "
        f"(create calls: {flaky.create_calls})"
    )


if __name__ == "__main__":
    main()
