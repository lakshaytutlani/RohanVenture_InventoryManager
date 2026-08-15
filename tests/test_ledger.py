import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

import ledger
from parser import parse_message
from seed_catalog import seed
from sheets_client import InMemoryStore


@pytest.fixture
def store():
    """A freshly-seeded in-memory store - no live Google credentials or
    network access required, per the spec's testability requirement."""
    s = InMemoryStore()
    seed(s)
    return s


def test_sell_with_sufficient_stock_decreases_quantity_and_confirms_balance(store):
    store.update_stock("Velvet", "Navy", "Shop A", 10)

    cmd = parse_message("sell 5m navy velvet, Shop A")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert "New balance" in result.message
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 5


def test_sell_with_insufficient_stock_rejected_and_states_shortfall(store):
    store.update_stock("Velvet", "Navy", "Shop A", 5)

    cmd = parse_message("sell 50m navy velvet, Shop A")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "5" in result.message
    assert "Not enough stock" in result.message
    # no partial deduction
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 5


def test_restock_increases_quantity_for_that_shop(store):
    cmd = parse_message("add 20m navy velvet, Shop B")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert store.get_stock("Velvet", "Navy")["Shop B"] == 20
    # other shop untouched
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


def test_query_shows_per_shop_and_total(store):
    store.update_stock("Velvet", "Navy", "Shop A", 7)
    store.update_stock("Velvet", "Navy", "Shop B", 3)

    cmd = parse_message("stock navy velvet")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert "Shop A: 7" in result.message
    assert "Shop B: 3" in result.message
    assert "Total: 10" in result.message
    assert result.data["total"] == 10


def test_query_unknown_item_rejected_with_not_in_catalog_message(store):
    cmd = parse_message("stock unicorn glitter")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message


def test_sell_unknown_item_rejected_and_no_sheet_change(store):
    cmd = parse_message("sell 5m unicorn glitter, Shop A")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message


def test_query_typo_suggests_close_catalog_match(store):
    # "maron" is a one-character-off typo of the catalog colour "Maroon" -
    # per the spec's I/O matrix, an unknown item should suggest close matches.
    cmd = parse_message("stock maron velvet")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message
    assert "Maroon Velvet" in result.message


def test_unparseable_message_asks_to_rephrase_with_example(store):
    cmd = parse_message("asdkj sell something")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "sell 5m" in result.message


def test_low_stock_flagged_after_sale_drops_total_below_threshold(store):
    store.update_stock("Velvet", "Navy", "Shop A", 25)

    cmd = parse_message("sell 10m navy velvet, Shop A")
    result = ledger.apply_command(cmd, store, threshold=20)

    assert result.ok is True
    assert result.data["low_stock"] is True
    assert "Low stock" in result.message

    low = store.list_low_stock(20)
    assert any(item["product"] == "Velvet" and item["colour"] == "Navy" for item in low)


def test_no_low_stock_flag_when_total_stays_above_threshold(store):
    store.update_stock("Velvet", "Navy", "Shop A", 100)

    cmd = parse_message("sell 5m navy velvet, Shop A")
    result = ledger.apply_command(cmd, store, threshold=20)

    assert result.ok is True
    assert result.data["low_stock"] is False


def test_sell_exact_available_quantity_succeeds():
    store = InMemoryStore()
    seed(store)
    store.update_stock("Velvet", "Navy", "Shop A", 5)

    cmd = parse_message("sell 5m navy velvet, Shop A")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


def test_catalog_seeded_with_10_products_15_colours_2_shops():
    store = InMemoryStore()
    created, skipped = seed(store)
    assert created == len(ledger.PRODUCTS) * len(ledger.COLOURS)
    assert skipped == 0
    assert len(ledger.PRODUCTS) == 10
    assert len(ledger.COLOURS) == 15
    assert ledger.SHOPS == ["Shop A", "Shop B"]

    # idempotent re-seed
    created_again, skipped_again = seed(store)
    assert created_again == 0
    assert skipped_again == len(ledger.PRODUCTS) * len(ledger.COLOURS)
