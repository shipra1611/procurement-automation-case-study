"""Tests for synthetic customer resolution and its fallbacks."""

from __future__ import annotations

from datetime import date

from customer_resolution import (
    Customer,
    CustomerResolver,
    OrderLocation,
    PastOrder,
    ResolverPolicy,
    Rule,
    ShadowLog,
    demo_resolver,
)

DAY = date(2030, 1, 15)
CHANNEL = "MARKETPLACE-A"


def order(key: str = "LOC-ALPHA", **kwargs) -> OrderLocation:
    return OrderLocation("DEMO-PO", CHANNEL, DAY, key, **kwargs)


def past(customer: str, day: date, key: str = "LOC-X", postal: str | None = None) -> PastOrder:
    return PastOrder(CHANNEL, None, key, postal, customer, day)


def test_history_beats_directory_and_flags_disagreement():
    answer = demo_resolver().resolve(order(site_code="SITE-1", postal_code="000111"))
    assert answer.customer_id == "CUST-01"
    assert answer.rule is Rule.HISTORY_SITE
    assert answer.directory_disagrees


def test_address_match_when_there_is_no_history():
    answer = demo_resolver().resolve(
        order("LOC-BETA", postal_code="000222", buyer_tax_id="DEMO-TAX-2")
    )
    assert (answer.customer_id, answer.rule) == ("CUST-02", Rule.ADDRESS)


def test_directory_is_the_last_fallback():
    answer = demo_resolver().resolve(order("LOC-GAMMA"))
    assert (answer.customer_id, answer.rule) == ("CUST-90", Rule.DIRECTORY)


def test_order_is_held_when_nothing_matches():
    answer = demo_resolver().resolve(order("LOC-DELTA"))
    assert answer.customer_id is None
    assert answer.rule is Rule.HELD


def test_future_and_same_day_orders_are_ignored():
    history = [past("C1", DAY), past("C1", date(2030, 2, 1))]
    answer = CustomerResolver([], history, {}).resolve(order("LOC-X"))
    assert answer.rule is Rule.HELD


def test_stale_history_is_ignored():
    history = [past("C1", date(2029, 1, 1)), past("C1", date(2029, 1, 2))]
    assert CustomerResolver([], history, {}).resolve(order("LOC-X")).rule is Rule.HELD


def test_tied_history_does_not_answer():
    history = [past("C1", date(2030, 1, 1)), past("C2", date(2030, 1, 2))]
    assert CustomerResolver([], history, {}).resolve(order("LOC-X")).rule is Rule.HELD


def test_postal_guard_blocks_location_only_history():
    customers = [Customer("C1", "000111", "T", "A")]
    history = [past("C1", date(2030, 1, d)) for d in (1, 2)]
    answer = CustomerResolver(customers, history, {}).resolve(
        order("LOC-X", postal_code="000999")
    )
    assert answer.rule is Rule.HELD


def test_ambiguous_address_is_not_guessed():
    twins = [
        Customer("C1", "000111", "T", "Maple Park"),
        Customer("C2", "000111", "T", "Maple Park"),
    ]
    answer = CustomerResolver(twins, [], {}).resolve(
        order("LOC-X", postal_code="000111", buyer_tax_id="T", address="Maple Park")
    )
    assert answer.rule is Rule.HELD


def test_channel_can_skip_address_matching():
    policy = ResolverPolicy(channels_without_address_matching=frozenset({CHANNEL}))
    customers = [Customer("C1", "000111", "T", "Maple Park")]
    answer = CustomerResolver(customers, [], {}, policy).resolve(
        order("LOC-X", postal_code="000111", buyer_tax_id="T")
    )
    assert answer.rule is Rule.HELD


def test_shadow_scorecard_counts_outcomes():
    resolver, log = demo_resolver(), ShadowLog()
    log.record(resolver.resolve(order(site_code="SITE-1")), "CUST-01")
    log.record(resolver.resolve(order("LOC-GAMMA")), "CUST-03")
    log.record(resolver.resolve(order("LOC-DELTA")), "CUST-02")
    assert log.scorecard() == {"same": 1, "different": 1, "held": 1}
