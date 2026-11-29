"""Tests for the synthetic approval workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from approval_workflow import (
    ApprovalWorkflow,
    DuplicateActionError,
    InMemoryOrderGateway,
    InvalidTransitionError,
    State,
    UnknownTokenError,
)

PO = "DEMO-PO-0001"


@pytest.fixture
def gateway():
    return InMemoryOrderGateway()


@pytest.fixture
def flow(gateway):
    return ApprovalWorkflow(gateway)


def test_happy_path(flow, gateway):
    token = flow.issue(PO).token
    assert flow.get(token).state is State.PENDING
    assert flow.approve(token, "a").state is State.APPROVED
    punched = flow.punch(token)
    assert punched.state is State.PUNCHED
    assert punched.order_id == gateway.orders[PO]


def test_preview_has_no_side_effects(flow, gateway):
    token = flow.issue(PO).token
    flow.get(token)
    assert flow.get(token).state is State.PENDING
    assert gateway.create_calls == 0


def test_cannot_punch_before_approval(flow, gateway):
    token = flow.issue(PO).token
    with pytest.raises(InvalidTransitionError):
        flow.punch(token)
    assert gateway.create_calls == 0


def test_rejected_token_is_terminal(flow, gateway):
    token = flow.issue(PO).token
    flow.reject(token, "a")
    with pytest.raises(DuplicateActionError):
        flow.approve(token, "a")
    with pytest.raises(DuplicateActionError):
        flow.punch(token)
    assert gateway.create_calls == 0


def test_cannot_reject_after_approval(flow):
    token = flow.issue(PO).token
    flow.approve(token, "a")
    with pytest.raises(InvalidTransitionError):
        flow.reject(token, "b")


def test_duplicate_approval_attempts(flow, gateway):
    token = flow.issue(PO).token
    flow.approve(token, "a")
    with pytest.raises(InvalidTransitionError):
        flow.approve(token, "b")
    flow.punch(token)
    with pytest.raises(DuplicateActionError):
        flow.approve(token, "b")
    with pytest.raises(DuplicateActionError):
        flow.punch(token)
    assert gateway.create_calls == 1


def test_second_token_cannot_create_second_order(flow, gateway):
    first = flow.issue(PO).token
    second = flow.issue(PO, allow_additional=True).token
    flow.approve(first, "a")
    flow.punch(first)
    with pytest.raises(DuplicateActionError):
        flow.approve(second, "b")
    assert gateway.create_calls == 1


def test_order_is_not_notified_twice(flow):
    flow.issue(PO)
    with pytest.raises(DuplicateActionError):
        flow.issue(PO)


def test_reissue_revokes_the_pending_token(flow):
    old = flow.issue(PO).token
    new = flow.reissue(PO).token
    assert new != old
    with pytest.raises(UnknownTokenError):
        flow.approve(old, "a")


def test_reissue_refused_after_decision(flow):
    token = flow.issue(PO).token
    flow.approve(token, "a")
    with pytest.raises(DuplicateActionError):
        flow.reissue(PO)


def test_unknown_token(flow):
    with pytest.raises(UnknownTokenError):
        flow.get("not-a-token")


def test_lost_response_is_reconciled_on_retry():
    gateway = InMemoryOrderGateway(lose_next_response=True)
    flow = ApprovalWorkflow(gateway)
    token = flow.issue(PO).token
    flow.approve(token, "a")
    with pytest.raises(TimeoutError):
        flow.punch(token)
    assert flow.get(token).state is State.APPROVED
    assert flow.punch(token).state is State.PUNCHED
    assert gateway.create_calls == 1


def test_punch_all_isolates_failures(flow, gateway):
    good = flow.issue(PO).token
    done = flow.issue("DEMO-PO-0002").token
    flow.reject(done, "a")
    outcomes = flow.punch_all([done, "missing", good], "a")
    assert outcomes[good] == State.PUNCHED.value
    assert outcomes[done].startswith("FAILED")
    assert outcomes["missing"].startswith("FAILED")
    assert gateway.create_calls == 1


def test_concurrent_clicks_create_one_order(flow, gateway):
    token = flow.issue(PO).token

    def click(actor: int) -> str:
        return flow.punch_all([token], f"actor-{actor}")[token]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(click, range(24)))
    assert outcomes.count(State.PUNCHED.value) == 1
    assert gateway.create_calls == 1
