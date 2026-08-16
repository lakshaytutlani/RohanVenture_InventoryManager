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
    """A fresh, empty in-memory store - no live Google credentials or
    network access required, per the repo's testability convention. Real
    (product, variant) items used by a test are seeded explicitly, since the
    catalog no longer comes bulk pre-populated."""
    s = InMemoryStore()
    seed(s)
    for product, variant in [
        ("Phoenix 0.8", "Royal Blue"),
        ("Mayur E60 0.8", "Design 12"),
        ("Polynova Sakka", "Cream"),
        ("BMD roof", "Grey"),
        ("BUS Print", "Floral"),
    ]:
        s.seed_item(product, variant)
    return s


# ---------------------------------------------------------------------------
# apply_batch
# ---------------------------------------------------------------------------


def test_apply_batch_all_valid_rows_increases_each_items_stock(store):
    rows = [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
        {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
        {"product": "Polynova Sakka", "variant": "Cream", "quantity": "3", "shop": "R1-KELTRON"},
        {"product": "BMD roof", "variant": "Grey", "quantity": "7", "shop": "R3"},
        {"product": "BUS Print", "variant": "Floral", "quantity": "12", "shop": "R1-KELTRON"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    assert all(r.ok for r in results)
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    assert store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5
    assert store.get_stock("Polynova Sakka", "Cream")["R1-KELTRON"] == 3
    assert store.get_stock("BMD roof", "Grey")["R3"] == 7
    assert store.get_stock("BUS Print", "Floral")["R1-KELTRON"] == 12


def test_apply_batch_one_invalid_row_does_not_block_valid_rows(store):
    rows = [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
        {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
        {"product": "Not A Real Product", "variant": "Nope", "quantity": "3", "shop": "R1-KELTRON"},
        {"product": "BMD roof", "variant": "Grey", "quantity": "7", "shop": "R3"},
        {"product": "BUS Print", "variant": "Floral", "quantity": "12", "shop": "R1-KELTRON"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    ok_flags = [r.ok for r in results]
    assert ok_flags == [True, True, False, True, True]
    # the bad row has a clear, non-empty reason
    assert results[2].message
    # valid rows were still applied - no rollback of good rows
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    assert store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5
    assert store.get_stock("BMD roof", "Grey")["R3"] == 7
    assert store.get_stock("BUS Print", "Floral")["R1-KELTRON"] == 12


def test_apply_batch_item_not_yet_added_rejected(store):
    rows = [{"product": "Phoenix 0.8", "variant": "Never Added", "quantity": "10", "shop": "R1-KELTRON"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "isn't in our catalog" in results[0].message


def test_apply_batch_missing_quantity_rejected_with_specific_reason(store):
    rows = [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "", "shop": "R1-KELTRON"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "quantity" in results[0].message.lower()
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0


def test_apply_batch_non_numeric_quantity_rejected_with_specific_reason(store):
    rows = [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "lots", "shop": "R1-KELTRON"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "not a number" in results[0].message.lower()
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0


def test_apply_batch_never_stops_on_failure_mixed_bad_rows(store):
    rows = [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "not-a-number", "shop": "R1-KELTRON"},
        {"product": "Unknown Thing", "variant": "Nope", "quantity": "5", "shop": "R1-KELTRON"},
        {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 3
    assert results[0].ok is False
    assert results[1].ok is False
    assert results[2].ok is True
    assert store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5


# ---------------------------------------------------------------------------
# parse_csv
# ---------------------------------------------------------------------------


def _file(text: str):
    """Build a stand-in for a Werkzeug FileStorage: anything with .read()."""
    return io.BytesIO(text.encode("utf-8"))


def test_parse_csv_valid_file_returns_rows_matching_form_shape():
    csv_text = (
        "product,variant,quantity,shop\n"
        "Phoenix 0.8,Royal Blue,10,R1-KELTRON\n"
        "Mayur E60 0.8,Design 12,5,R2-ALAM\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))

    assert error is None
    assert rows == [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
        {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
    ]


def test_parse_csv_valid_file_applies_same_as_form_rows(store):
    csv_text = (
        "product,variant,quantity,shop\n"
        "Phoenix 0.8,Royal Blue,10,R1-KELTRON\n"
        "Mayur E60 0.8,Design 12,5,R2-ALAM\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))
    assert error is None

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert all(r.ok for r in results)
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    assert store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5


def test_parse_csv_wrong_headers_rejected_before_any_row_applied():
    csv_text = "item,color,qty,location\nPhoenix 0.8,Royal Blue,10,R1-KELTRON\n"

    rows, error = bulk_entry.parse_csv(_file(csv_text))

    assert rows is None
    assert error is not None
    assert "header" in error.lower()


def test_parse_csv_old_colour_header_rejected():
    # The old "colour" header name is gone - "variant" is required now.
    csv_text = "product,colour,quantity,shop\nPhoenix 0.8,Royal Blue,10,R1-KELTRON\n"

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
    rows, error = bulk_entry.parse_csv(_file("product,variant,quantity,shop\n"))

    assert rows is None
    assert error is not None


def test_parse_csv_too_many_rows_rejected_before_any_row_applied(store):
    header = "product,variant,quantity,shop\n"
    body = "Phoenix 0.8,Royal Blue,1,R1-KELTRON\n" * (bulk_entry.MAX_ROWS + 1)

    rows, error = bulk_entry.parse_csv(_file(header + body))

    assert rows is None
    assert error is not None
    assert "many rows" in error.lower()
    # nothing applied - store untouched
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0


# ---------------------------------------------------------------------------
# _coerce_quantity / quantity edge cases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_qty", ["nan", "inf", "-inf", "infinity", "NaN"])
def test_apply_batch_non_finite_quantity_rejected(store, bad_qty):
    rows = [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": bad_qty, "shop": "R1-KELTRON"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is False
    assert "finite" in results[0].message.lower()
    # no corruption of stock
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 0


def test_apply_batch_thousands_separator_quantity_accepted(store):
    rows = [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "1,000", "shop": "R1-KELTRON"}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is True
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 1000


# ---------------------------------------------------------------------------
# apply_batch - non-dict rows
# ---------------------------------------------------------------------------


def test_apply_batch_non_dict_row_rejected_without_crashing_or_blocking_others(store):
    rows = [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
        "not a dict",
        123,
        None,
        {"product": "Mayur E60 0.8", "variant": "Design 12", "quantity": "5", "shop": "R2-ALAM"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 5
    assert results[0].ok is True
    assert results[1].ok is False
    assert results[2].ok is False
    assert results[3].ok is False
    assert results[4].ok is True
    # valid rows before and after the bad ones were still applied
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    assert store.get_stock("Mayur E60 0.8", "Design 12")["R2-ALAM"] == 5


# ---------------------------------------------------------------------------
# shop normalization
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("shop_value", ["r1-keltron", "R1-KELTRON", " R1-Keltron ", "r1-Keltron"])
def test_apply_batch_shop_value_case_and_whitespace_normalized(store, shop_value):
    rows = [{"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": shop_value}]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert results[0].ok is True
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10


# ---------------------------------------------------------------------------
# row echo restricted to known fields
# ---------------------------------------------------------------------------


def test_apply_batch_row_echo_restricted_to_known_fields(store):
    rows = [
        {
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "quantity": "10",
            "shop": "R1-KELTRON",
            "__proto__": "evil",
            "extra_field": "unexpected",
        }
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert len(results) == 1
    assert set(results[0].row.keys()) == {"product", "variant", "quantity", "shop", "remarks"}
    assert "extra_field" not in results[0].row
    assert "__proto__" not in results[0].row


# ---------------------------------------------------------------------------
# remarks passthrough -> movement log
# ---------------------------------------------------------------------------


def test_apply_batch_row_with_remarks_logs_them_on_the_movement(store):
    rows = [
        {
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "quantity": "10",
            "shop": "R1-KELTRON",
            "remarks": "invoice #42",
        }
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert results[0].ok is True
    movements = store.list_movements()
    assert len(movements) == 1
    assert movements[0]["remarks"] == "invoice #42"
    assert movements[0]["product"] == "Phoenix 0.8"
    assert movements[0]["variant"] == "Royal Blue"
    assert movements[0]["shop"] == "R1-KELTRON"
    assert movements[0]["type"] == "add"
    assert movements[0]["quantity"] == 10
    assert movements[0]["balance"] == 10


def test_apply_batch_row_without_remarks_logs_empty_remarks_and_still_applies(store):
    rows = [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "quantity": "10", "shop": "R1-KELTRON"},
    ]

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert results[0].ok is True
    assert store.get_stock("Phoenix 0.8", "Royal Blue")["R1-KELTRON"] == 10
    movements = store.list_movements()
    assert len(movements) == 1
    assert movements[0]["remarks"] == ""


def test_parse_csv_with_remarks_column_returns_rows_including_remarks():
    csv_text = (
        "product,variant,quantity,shop,remarks\n"
        "Phoenix 0.8,Royal Blue,10,R1-KELTRON,invoice #42\n"
        "Mayur E60 0.8,Design 12,5,R2-ALAM,\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))

    assert error is None
    assert rows == [
        {
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "quantity": "10",
            "shop": "R1-KELTRON",
            "remarks": "invoice #42",
        },
        {
            "product": "Mayur E60 0.8",
            "variant": "Design 12",
            "quantity": "5",
            "shop": "R2-ALAM",
            "remarks": "",
        },
    ]


def test_parse_csv_with_remarks_column_applies_and_logs_movement(store):
    csv_text = (
        "product,variant,quantity,shop,remarks\n"
        "Phoenix 0.8,Royal Blue,10,R1-KELTRON,invoice #42\n"
    )

    rows, error = bulk_entry.parse_csv(_file(csv_text))
    assert error is None

    results = bulk_entry.apply_batch(rows, store, threshold=20)

    assert results[0].ok is True
    movements = store.list_movements()
    assert len(movements) == 1
    assert movements[0]["remarks"] == "invoice #42"
