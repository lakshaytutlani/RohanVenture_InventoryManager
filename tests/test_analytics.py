import datetime
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import analytics


def _ist_ts(days_ago=0):
    """A timestamp string in the same IST-ISO format sheets_client.py writes,
    `days_ago` days before now."""
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    when = datetime.datetime.now(ist) - datetime.timedelta(days=days_ago)
    return when.isoformat()


def _movement(product, variant, movement_type, quantity, days_ago=0, shop="R1-KELTRON"):
    return {
        "timestamp": _ist_ts(days_ago),
        "product": product,
        "variant": variant,
        "shop": shop,
        "type": movement_type,
        "quantity": quantity,
        "balance": 0,
        "remarks": "",
    }


def _stock_row(product, variant, **shop_qty):
    return {"product": product, "variant": variant, **shop_qty}


# ---------------------------------------------------------------------------
# top_received / top_selling
# ---------------------------------------------------------------------------


def test_top_received_ranks_by_total_add_quantity_descending():
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", 10),
        _movement("Phoenix 0.8", "Royal Blue", "add", 5),
        _movement("Mayur E60 0.8", "Design 12", "add", 30),
        _movement("Polynova Sakka", "Cream", "add", 1),
        # sells shouldn't count toward "most received"
        _movement("Mayur E60 0.8", "Design 12", "sell", 100),
    ]

    result = analytics.top_received(movements)

    assert [(r["product"], r["variant"], r["total"]) for r in result] == [
        ("Mayur E60 0.8", "Design 12", 30),
        ("Phoenix 0.8", "Royal Blue", 15),
        ("Polynova Sakka", "Cream", 1),
    ]


def test_top_selling_ranks_by_total_sell_quantity_descending():
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "sell", 3),
        _movement("Mayur E60 0.8", "Design 12", "sell", 40),
        _movement("Mayur E60 0.8", "Design 12", "sell", 10),
        # adds shouldn't count toward "fastest selling"
        _movement("Phoenix 0.8", "Royal Blue", "add", 500),
    ]

    result = analytics.top_selling(movements)

    assert [(r["product"], r["variant"], r["total"]) for r in result] == [
        ("Mayur E60 0.8", "Design 12", 50),
        ("Phoenix 0.8", "Royal Blue", 3),
    ]


def test_top_received_respects_limit():
    movements = [
        _movement(f"Product {i}", "V", "add", i) for i in range(1, 16)
    ]

    result = analytics.top_received(movements, limit=10)

    assert len(result) == 10
    assert result[0]["total"] == 15  # highest quantity first


def test_top_received_empty_movements_returns_empty_list():
    assert analytics.top_received([]) == []


def test_top_selling_empty_movements_returns_empty_list():
    assert analytics.top_selling([]) == []


def test_top_received_tie_shows_both_items_in_stable_order():
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", 10),
        _movement("Mayur E60 0.8", "Design 12", "add", 10),
    ]

    result = analytics.top_received(movements)

    assert len(result) == 2
    totals = {(r["product"], r["variant"]): r["total"] for r in result}
    assert totals == {
        ("Phoenix 0.8", "Royal Blue"): 10,
        ("Mayur E60 0.8", "Design 12"): 10,
    }
    # deterministic ordering on tie, not accidental dict/insertion order
    assert [r["product"] for r in result] == sorted(r["product"] for r in result)


# ---------------------------------------------------------------------------
# longest_in_stock
# ---------------------------------------------------------------------------


def test_longest_in_stock_ranks_by_days_since_last_movement_descending():
    stock = [
        _stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5}),
        _stock_row("Mayur E60 0.8", "Design 12", **{"R1-KELTRON": 2}),
    ]
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", 5, days_ago=30),
        _movement("Mayur E60 0.8", "Design 12", "add", 2, days_ago=1),
    ]

    result = analytics.longest_in_stock(stock, movements)

    assert [r["product"] for r in result] == ["Phoenix 0.8", "Mayur E60 0.8"]
    assert result[0]["days_since_last_movement"] > result[1]["days_since_last_movement"]


def test_longest_in_stock_excludes_sold_out_items():
    stock = [
        _stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 0, "R2-ALAM": 0, "R3": 0}),
        _stock_row("Mayur E60 0.8", "Design 12", **{"R1-KELTRON": 5}),
    ]
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", 10, days_ago=100),
        _movement("Phoenix 0.8", "Royal Blue", "sell", 10, days_ago=5),
        _movement("Mayur E60 0.8", "Design 12", "add", 5, days_ago=2),
    ]

    result = analytics.longest_in_stock(stock, movements)

    products = [r["product"] for r in result]
    assert "Phoenix 0.8" not in products
    assert "Mayur E60 0.8" in products


def test_longest_in_stock_uses_most_recent_movement_not_first():
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 20})]
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", 10, days_ago=50),
        _movement("Phoenix 0.8", "Royal Blue", "add", 10, days_ago=3),
    ]

    result = analytics.longest_in_stock(stock, movements)

    assert len(result) == 1
    assert result[0]["days_since_last_movement"] < 4


def test_longest_in_stock_empty_movements_returns_empty_list():
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5})]

    assert analytics.longest_in_stock(stock, []) == []


def test_longest_in_stock_empty_stock_returns_empty_list():
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", 5, days_ago=1)]

    assert analytics.longest_in_stock([], movements) == []


def test_longest_in_stock_respects_limit():
    stock = [_stock_row(f"Product {i}", "V", **{"R1-KELTRON": 1}) for i in range(1, 16)]
    movements = [_movement(f"Product {i}", "V", "add", 1, days_ago=i) for i in range(1, 16)]

    result = analytics.longest_in_stock(stock, movements, limit=10)

    assert len(result) == 10


def test_longest_in_stock_tie_shows_both_items_in_stable_order():
    stock = [
        _stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5}),
        _stock_row("Mayur E60 0.8", "Design 12", **{"R1-KELTRON": 5}),
    ]
    same_timestamp = _ist_ts(days_ago=7)
    movements = [
        {
            "timestamp": same_timestamp,
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "shop": "R1-KELTRON",
            "type": "add",
            "quantity": 5,
            "balance": 5,
            "remarks": "",
        },
        {
            "timestamp": same_timestamp,
            "product": "Mayur E60 0.8",
            "variant": "Design 12",
            "shop": "R1-KELTRON",
            "type": "add",
            "quantity": 5,
            "balance": 5,
            "remarks": "",
        },
    ]

    result = analytics.longest_in_stock(stock, movements)

    assert len(result) == 2
    assert [r["product"] for r in result] == sorted(r["product"] for r in result)


def test_longest_in_stock_item_with_stock_but_no_movement_history_excluded():
    """An item can have stock without any logged movement (e.g. seeded then
    updated by a path that skipped log_movement) - "days since last
    movement" is undefined for it, so it shouldn't appear rather than crash
    or show a bogus value."""
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5})]

    result = analytics.longest_in_stock(stock, [])

    assert result == []


def test_longest_in_stock_excludes_entry_with_malformed_timestamp():
    """A non-ISO timestamp is unparseable, so per _parse_timestamp's
    defensive-parsing docstring it's treated as "no usable timestamp" for
    that entry - here it's the item's only movement, so the item ends up
    with no usable history at all and is excluded, not crashed on."""
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5})]
    movements = [
        {
            "timestamp": "not-a-real-timestamp",
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "shop": "R1-KELTRON",
            "type": "add",
            "quantity": 5,
            "balance": 5,
            "remarks": "",
        }
    ]

    result = analytics.longest_in_stock(stock, movements)

    assert result == []


# ---------------------------------------------------------------------------
# Defensive-input hardening: key completeness, casing/whitespace matching,
# case-insensitive type, negative-value clamping, limit validation
# ---------------------------------------------------------------------------


def test_top_received_excludes_entry_missing_variant():
    """A key needs *both* product and variant - an entry with one but not
    the other isn't a valid item identity and shouldn't be silently grouped
    under a bogus (product, None)/(product, "") key."""
    movements = [
        _movement("Phoenix 0.8", "", "add", 10),
        _movement("Phoenix 0.8", "Royal Blue", "add", 7),
    ]

    result = analytics.top_received(movements)

    assert result == [{"product": "Phoenix 0.8", "variant": "Royal Blue", "total": 7}]


def test_top_received_type_comparison_is_case_insensitive():
    """Movement type is only ever written as "add"/"sell" by this codebase,
    but a hand-edited Sheets row could differ in casing."""
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "ADD", 10),
        _movement("Phoenix 0.8", "Royal Blue", "Add", 5),
    ]

    result = analytics.top_received(movements)

    assert result == [{"product": "Phoenix 0.8", "variant": "Royal Blue", "total": 15}]


def test_top_received_coerces_string_quantities():
    """Movement quantities can come back as strings from a real Sheets cell
    - the public function should coerce them the same as numeric input."""
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", "10"),
        _movement("Phoenix 0.8", "Royal Blue", "add", "5"),
    ]

    result = analytics.top_received(movements)

    assert result == [{"product": "Phoenix 0.8", "variant": "Royal Blue", "total": 15.0}]


def test_top_received_clamps_negative_quantity_to_zero():
    """A negative quantity (e.g. a hand-entered correction) shouldn't be
    able to drag the running total below what the positive entries alone
    would produce."""
    movements = [
        _movement("Phoenix 0.8", "Royal Blue", "add", -10),
        _movement("Phoenix 0.8", "Royal Blue", "add", 3),
    ]

    result = analytics.top_received(movements)

    assert result == [{"product": "Phoenix 0.8", "variant": "Royal Blue", "total": 3.0}]


def test_top_received_negative_limit_behaves_like_zero():
    """A negative limit shouldn't silently drop the last-ranked item via
    Python's list[:negative] slicing - it should behave like limit=0."""
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", 10)]

    assert analytics.top_received(movements, limit=-1) == []
    assert analytics.top_received(movements, limit=0) == []


def test_longest_in_stock_negative_limit_behaves_like_zero():
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5})]
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", 5, days_ago=1)]

    assert analytics.longest_in_stock(stock, movements, limit=-1) == []


def test_longest_in_stock_coerces_string_stock_and_quantity_values():
    """Both the per-shop stock cells and movement quantities can come back
    as strings from a real Sheets row."""
    stock = [_stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": "5"})]
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", "5", days_ago=1)]

    result = analytics.longest_in_stock(stock, movements)

    assert len(result) == 1
    assert result[0]["product"] == "Phoenix 0.8"
    assert result[0]["variant"] == "Royal Blue"


def test_longest_in_stock_clamps_negative_shop_stock_to_zero():
    """A negative per-shop stock value shouldn't be able to offset other
    shops' positive totals and hide a genuinely in-stock item, nor should it
    make an otherwise-empty item look like it has stock on its own."""
    stock = [
        _stock_row("Phoenix 0.8", "Royal Blue", **{"R1-KELTRON": 5, "R2-ALAM": -5}),
    ]
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", 5, days_ago=1)]

    result = analytics.longest_in_stock(stock, movements)

    assert len(result) == 1
    assert result[0]["product"] == "Phoenix 0.8"


def test_longest_in_stock_matches_stock_row_to_movements_despite_casing_and_whitespace():
    """A stock row and its movement entries should still match on identity
    even if casing/whitespace differs between the two (e.g. a hand-edited
    Sheets cell) - matching ledger.resolve_item's case-insensitive variant
    precedent. The displayed value should still be whatever the stock row
    actually stored, not the lower-cased matching key."""
    stock = [_stock_row(" Phoenix 0.8 ", "royal blue", **{"R1-KELTRON": 5})]
    movements = [_movement("Phoenix 0.8", "Royal Blue", "add", 5, days_ago=1)]

    result = analytics.longest_in_stock(stock, movements)

    assert len(result) == 1
    assert result[0]["product"] == " Phoenix 0.8 "
    assert result[0]["variant"] == "royal blue"
