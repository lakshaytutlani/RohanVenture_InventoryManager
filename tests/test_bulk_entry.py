import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

import bulk_entry
from seed_catalog import seed
from sheets_client import InMemoryStore


@pytest.fixture
def store():
    """A freshly-seeded in-memory store - no live Google credentials or
    network access required, per the repo's testability convention."""
    s = InMemoryStore()
    seed(s)
    return s


def _file(text: str):
    """Build a stand-in for a Werkzeug FileStorage: anything with .read()."""
    return io.BytesIO(text.encode("utf-8"))


# ---------------------------------------------------------------------------
# apply_batch
# ---------------------------------------------------------------------------


def test_apply_batch_all_valid_rows_increases_each_items_stock(store):
    rows = [
        {"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"},
        {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
        {"product": "Silk Satin", "colour": "Gold", "quantity": "3", "shop": "Shop A"},
        {"product": "Faux Fur", "colour": "Black", "quantity": "7", "shop": "Shop B"},
        {"product": "Linen Blend", "colour": "Beige", "quantity": "12", "shop": "Shop A"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    assert all(r.ok for r in results)
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 10
    assert store.get_stock("Chenille", "Red")["Shop B"] == 5
    assert store.get_stock("Silk Satin", "Gold")["Shop A"] == 3
    assert store.get_stock("Faux Fur", "Black")["Shop B"] == 7
    assert store.get_stock("Linen Blend", "Beige")["Shop A"] == 12


def test_apply_batch_one_invalid_row_does_not_block_valid_rows(store):
    rows = [
        {"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"},
        {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
        {"product": "Not A Real Product", "colour": "Nope", "quantity": "3", "shop": "Shop A"},
        {"product": "Faux Fur", "colour": "Black", "quantity": "7", "shop": "Shop B"},
        {"product": "Linen Blend", "colour": "Beige", "quantity": "12", "shop": "Shop A"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    ok_flags = [r.ok for r in results]
    assert ok_flags == [True, True, False, True, True]
    # the bad row has a clear, non-empty reason
    assert results[2].message
    # valid rows were still applied - no rollback of good rows
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 10
    assert store.get_stock("Chenille", "Red")["Shop B"] == 5
    assert store.get_stock("Faux Fur", "Black")["Shop B"] == 7
    assert store.get_stock("Linen Blend", "Beige")["Shop A"] == 12


def test_apply_batch_missing_quantity_rejected_with_specific_reason(store):
    rows = [{"product": "Velvet", "colour": "Navy", "quantity": "", "shop": "Shop A"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "quantity" in results[0].message.lower()
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


def test_apply_batch_non_numeric_quantity_rejected_with_specific_reason(store):
    rows = [{"product": "Velvet", "colour": "Navy", "quantity": "lots", "shop": "Shop A"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "not a number" in results[0].message.lower()
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


def test_apply_batch_never_stops_on_failure_mixed_bad_rows(store):
    rows = [
        {"product": "Velvet", "colour": "Navy", "quantity": "not-a-number", "shop": "Shop A"},
        {"product": "Unknown Thing", "colour": "Nope", "quantity": "5", "shop": "Shop A"},
        {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 3
    assert results[0].ok is False
    assert results[1].ok is False
    assert results[2].ok is True
    assert store.get_stock("Chenille", "Red")["Shop B"] == 5


# ---------------------------------------------------------------------------
# parse_csv
# ---------------------------------------------------------------------------


def test_parse_csv_valid_file_returns_rows_matching_form_shape():
    csv_text = (
        "product,colour,quantity,shop\n"
        "Velvet,Navy,10,Shop A\n"
        "Chenille,Red,5,Shop B\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))

    assert error is None
    assert rows == [
        {"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"},
        {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
    ]


def test_parse_csv_valid_file_applies_same_as_form_rows(store):
    csv_text = (
        "product,colour,quantity,shop\n"
        "Velvet,Navy,10,Shop A\n"
        "Chenille,Red,5,Shop B\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))
    assert error is None

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert all(r.ok for r in results)
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 10
    assert store.get_stock("Chenille", "Red")["Shop B"] == 5


def test_parse_csv_wrong_headers_rejected_before_any_row_applied():
    csv_text = "item,color,qty,location\nVelvet,Navy,10,Shop A\n"

    rows, error = bulk_entry.parse_csv(_file(csv_text))

    assert rows is None
    assert error is not None
    assert "header" in error.lower()


def test_parse_csv_empty_file_rejected():
    rows, error = bulk_entry.parse_csv(_file(""))

    assert rows is None
    assert error is not None
    assert "empty" in error.lower()


def test_parse_csv_headers_only_no_data_rows_rejected():
    rows, error = bulk_entry.parse_csv(_file("product,colour,quantity,shop\n"))

    assert rows is None
    assert error is not None


def test_parse_csv_too_many_rows_rejected_before_any_row_applied(store):
    header = "product,colour,quantity,shop\n"
    body = "Velvet,Navy,1,Shop A\n" * (bulk_entry.MAX_ROWS + 1)

    rows, error = bulk_entry.parse_csv(_file(header + body))

    assert rows is None
    assert error is not None
    assert "many rows" in error.lower()
    # nothing applied - store untouched
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


# ---------------------------------------------------------------------------
# _coerce_quantity / quantity edge cases (fixes 1 & 2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_qty", ["nan", "inf", "-inf", "infinity", "NaN"])
def test_apply_batch_non_finite_quantity_rejected(store, bad_qty):
    rows = [{"product": "Velvet", "colour": "Navy", "quantity": bad_qty, "shop": "Shop A"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "finite" in results[0].message.lower()
    # no corruption of stock
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 0


def test_apply_batch_thousands_separator_quantity_accepted(store):
    rows = [{"product": "Velvet", "colour": "Navy", "quantity": "1,000", "shop": "Shop A"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is True
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 1000


# ---------------------------------------------------------------------------
# apply_batch - non-dict rows (fix 4)
# ---------------------------------------------------------------------------


def test_apply_batch_non_dict_row_rejected_without_crashing_or_blocking_others(store):
    rows = [
        {"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": "Shop A"},
        "not a dict",
        123,
        None,
        {"product": "Chenille", "colour": "Red", "quantity": "5", "shop": "Shop B"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    assert results[0].ok is True
    assert results[1].ok is False
    assert results[2].ok is False
    assert results[3].ok is False
    assert results[4].ok is True
    # valid rows before and after the bad ones were still applied
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 10
    assert store.get_stock("Chenille", "Red")["Shop B"] == 5


# ---------------------------------------------------------------------------
# shop normalization (fix 5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("shop_value", ["shop a", "SHOP A", " Shop A ", "Shop a"])
def test_apply_batch_shop_value_case_and_whitespace_normalized(store, shop_value):
    rows = [{"product": "Velvet", "colour": "Navy", "quantity": "10", "shop": shop_value}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is True
    assert store.get_stock("Velvet", "Navy")["Shop A"] == 10


# ---------------------------------------------------------------------------
# row echo restricted to known fields (fix 6)
# ---------------------------------------------------------------------------


def test_apply_batch_row_echo_restricted_to_known_fields(store):
    rows = [
        {
            "product": "Velvet",
            "colour": "Navy",
            "quantity": "10",
            "shop": "Shop A",
            "__proto__": "evil",
            "extra_field": "unexpected",
        }
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert set(results[0].row.keys()) == {"product", "colour", "quantity", "shop"}
    assert "extra_field" not in results[0].row
    assert "__proto__" not in results[0].row
