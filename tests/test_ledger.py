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
    """A fresh, empty in-memory store - no live Google credentials or
    network access required, per the repo's testability convention. The real
    catalog starts empty (no bulk pre-seeding); individual tests seed only
    the specific (product, variant) items they need."""
    s = InMemoryStore()
    seed(s)  # no-op bootstrap - confirms it doesn't blow up / add anything
    return s


def test_sell_with_sufficient_stock_decreases_quantity_and_confirms_balance(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 10)

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert "New balance" in result.message
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 5


def test_sell_with_insufficient_stock_rejected_and_states_shortfall(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 5)

    cmd = parse_message("sell 50m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "5" in result.message
    assert "Not enough stock" in result.message
    # no partial deduction
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 5


def test_restock_increases_quantity_for_that_shop(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")

    cmd = parse_message("add 20m Royal Blue Phoenix 0.8, R2-ALAM")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R2-ALAM"] == 20
    # other shops untouched
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R3"] == 0


def test_query_shows_per_shop_and_total(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 7)
    store.update_stock("Phoenix 0.8", "Royal Blue", "R2-ALAM", 3)

    cmd = parse_message("stock Royal Blue Phoenix 0.8")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert "R1-KELTRON: 7" in result.message
    assert "R2-ALAM: 3" in result.message
    assert "Total: 10" in result.message
    assert result.data["total"] == 10


def test_query_unknown_item_rejected_with_not_in_catalog_message(store):
    cmd = parse_message("stock unicorn glitter")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message


def test_sell_unknown_item_rejected_and_no_sheet_change(store):
    cmd = parse_message("sell 5m unicorn glitter Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message


def test_query_typo_suggests_close_catalog_match(store):
    # Suggestions only ever come from what's actually in the catalog right
    # now (per the I/O matrix: "Suggests close matches from existing catalog
    # if any") - not a fixed variant vocabulary, since variants are free text.
    store.seed_item("Phoenix 0.8", "Royal Blue")

    cmd = parse_message("stock Royl Blue Phoenix 0.8")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message
    assert "Phoenix 0.8" in result.message
    assert "Royal Blue" in result.message


def test_query_no_suggestions_when_catalog_empty(store):
    cmd = parse_message("stock Royal Blue Phoenix 0.8")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "isn't in our catalog" in result.message
    assert "Did you mean" not in result.message


def test_unparseable_message_asks_to_rephrase_with_example(store):
    cmd = parse_message("asdkj sell something")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "sell 5m" in result.message


def test_old_shop_code_rejected_with_valid_shop_list(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, Shop A")
    assert cmd.type == "sell"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.shop == "Shop A"

    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert "valid shop" in result.message
    for shop in ledger.SHOPS:
        assert shop in result.message


def test_low_stock_flagged_after_sale_drops_total_below_threshold(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 25)

    cmd = parse_message("sell 10m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store, threshold=20)

    assert result.ok is True
    assert result.data["low_stock"] is True
    assert "Low stock" in result.message

    low = store.list_low_stock(20)
    assert any(item["product"] == "Phoenix 0.8" and item["variant"] == "Royal Blue" for item in low)


def test_no_low_stock_flag_when_total_stays_above_threshold(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 100)

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store, threshold=20)

    assert result.ok is True
    assert result.data["low_stock"] is False


def test_sell_exact_available_quantity_succeeds():
    store = InMemoryStore()
    seed(store)
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 5)

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0


def test_catalog_starts_empty_and_seed_is_a_no_op():
    store = InMemoryStore()
    created, skipped = seed(store)

    assert created == 0
    assert skipped == 0
    assert store.get_all_stock() == []

    assert ledger.PRODUCTS == [
        "Phoenix 0.8",
        "Mayur E60 0.8",
        "Polynova Sakka",
        "BMD roof",
        "BUS Print",
        "Matting",
        "Mangolian",
        "Polynova Nappa",
    ]
    assert ledger.SHOPS == ["R1-KELTRON", "R2-ALAM", "R3"]


# ---------------------------------------------------------------------------
# resolve_item - product prefix/suffix matching against live store rows
# ---------------------------------------------------------------------------


def test_resolve_item_variant_first_order(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    assert ledger.resolve_item("Royal Blue Phoenix 0.8", store) == ("Phoenix 0.8", "Royal Blue")


def test_resolve_item_product_first_order(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    assert ledger.resolve_item("Phoenix 0.8 Royal Blue", store) == ("Phoenix 0.8", "Royal Blue")


def test_resolve_item_case_insensitive(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    assert ledger.resolve_item("royal blue phoenix 0.8", store) == ("Phoenix 0.8", "Royal Blue")


def test_resolve_item_multiword_product_name(store):
    store.seed_item("Mayur E60 0.8", "Design 12")
    assert ledger.resolve_item("Design 12 Mayur E60 0.8", store) == ("Mayur E60 0.8", "Design 12")
    assert ledger.resolve_item("Mayur E60 0.8 Design 12", store) == ("Mayur E60 0.8", "Design 12")


def test_resolve_item_variant_not_yet_added_returns_none(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    # Product name recognized, but this variant was never added.
    assert ledger.resolve_item("Emerald Green Phoenix 0.8", store) is None


def test_resolve_item_unknown_product_returns_none(store):
    assert ledger.resolve_item("Royal Blue Unicorn Fabric", store) is None


def test_resolve_item_product_name_alone_no_variant_returns_none(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    assert ledger.resolve_item("Phoenix 0.8", store) is None


def test_resolve_item_empty_text_returns_none(store):
    assert ledger.resolve_item("", store) is None
    assert ledger.resolve_item(None, store) is None


def test_resolve_item_tries_all_prefix_suffix_orderings_before_giving_up(store):
    """A naive resolve_item that stops at the first non-empty remainder for a
    given product (e.g. always tries prefix before suffix, and never falls
    back to suffix once a non-empty-but-invalid prefix remainder was found)
    would incorrectly return None here: the prefix-derived remainder
    ("Special BUS Print") doesn't match any live variant, but the
    suffix-derived remainder ("BUS Print Special") does. Both orderings must
    be tried for the product before concluding "not in catalog"."""
    store.seed_item("BUS Print", "BUS Print Special")

    assert ledger.resolve_item("BUS Print Special BUS Print", store) == (
        "BUS Print",
        "BUS Print Special",
    )


# ---------------------------------------------------------------------------
# seed_item - case-insensitive duplicate detection (InMemoryStore)
# ---------------------------------------------------------------------------


def test_seed_item_rejects_case_insensitive_duplicate():
    store = InMemoryStore()
    assert store.seed_item("Phoenix 0.8", "Royal Blue") is True
    # Same variant, different casing/whitespace - must be rejected, not
    # silently create a second row that resolve_item() could never reach
    # again (its lookup is keyed by .lower()).
    assert store.seed_item("Phoenix 0.8", "royal blue") is False
    assert store.seed_item("Phoenix 0.8", "  ROYAL BLUE  ") is False
    assert len(store.get_all_stock()) == 1


def test_seed_item_case_insensitive_duplicate_check_scoped_to_same_product():
    store = InMemoryStore()
    store.seed_item("Phoenix 0.8", "Royal Blue")
    # Same variant text under a *different* product is not a duplicate.
    assert store.seed_item("BMD roof", "royal blue") is True
    assert len(store.get_all_stock()) == 2


# ---------------------------------------------------------------------------
# apply_command - at most one get_all_stock() call per unresolved command
# ---------------------------------------------------------------------------


class _CountingStoreSpy:
    """Wraps a real store and counts get_all_stock() calls, so a test can
    assert resolve_item()/close_matches() aren't each independently
    re-fetching the whole sheet for the same unresolved command."""

    def __init__(self, inner):
        self._inner = inner
        self.get_all_stock_calls = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def get_all_stock(self):
        self.get_all_stock_calls += 1
        return self._inner.get_all_stock()


def test_apply_command_unresolved_item_fetches_stock_only_once(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    spy = _CountingStoreSpy(store)

    cmd = parse_message("stock Royl Blue Phoenix 0.8")  # typo -> unresolved, triggers close_matches
    result = ledger.apply_command(cmd, spy)

    assert result.ok is False
    assert "Did you mean" in result.message
    assert spy.get_all_stock_calls == 1


# ---------------------------------------------------------------------------
# Movement logging
# ---------------------------------------------------------------------------


def test_successful_sell_writes_exactly_one_movement_entry(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 10)

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    movements = store.list_movements()
    assert len(movements) == 1
    entry = movements[0]
    assert entry["product"] == "Phoenix 0.8"
    assert entry["variant"] == "Royal Blue"
    assert entry["shop"] == "R1-KELTRON"
    assert entry["type"] == "sell"
    assert entry["quantity"] == 5
    assert entry["balance"] == 5
    assert entry["remarks"] == ""
    assert entry["timestamp"]
    assert entry["timestamp"].endswith("+05:30")  # IST offset


def test_successful_add_writes_exactly_one_movement_entry_with_remarks_passthrough(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")

    cmd = parse_message("add 20m Royal Blue Phoenix 0.8, R2-ALAM")
    result = ledger.apply_command(cmd, store, comment="from invoice #99")

    assert result.ok is True
    movements = store.list_movements()
    assert len(movements) == 1
    entry = movements[0]
    assert entry["product"] == "Phoenix 0.8"
    assert entry["variant"] == "Royal Blue"
    assert entry["shop"] == "R2-ALAM"
    assert entry["type"] == "add"
    assert entry["quantity"] == 20
    assert entry["balance"] == 20
    assert entry["remarks"] == "from invoice #99"


def test_query_command_writes_no_movement_entry(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 7)

    cmd = parse_message("stock Royal Blue Phoenix 0.8")
    result = ledger.apply_command(cmd, store)

    assert result.ok is True
    assert store.list_movements() == []


def test_failed_sell_writes_no_movement_entry(store):
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 5)

    cmd = parse_message("sell 50m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, store)

    assert result.ok is False
    assert store.list_movements() == []


def test_log_movement_failure_does_not_affect_reported_success(store):
    """Same fire-and-forget treatment as the existing low-stock check: a
    store.log_movement failure must never turn an already-applied sell/add
    into a reported failure."""
    store.seed_item("Phoenix 0.8", "Royal Blue")
    store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 10)

    class _BoomOnLogMovement:
        def __getattr__(self, name):
            return getattr(store, name)

        def log_movement(self, *args, **kwargs):
            raise RuntimeError("movements sheet unreachable")

    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    result = ledger.apply_command(cmd, _BoomOnLogMovement())

    assert result.ok is True
    assert "New balance" in result.message
    # the stock change itself was still applied
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 5
