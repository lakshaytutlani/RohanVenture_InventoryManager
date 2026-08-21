import os
import sys
import threading
import time
from unittest.mock import MagicMock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from sheets_client import STOCK_HEADERS, GoogleSheetsStore, InMemoryStore, SheetsAPIError

# These tests exercise GoogleSheetsStore's logic in isolation from real
# gspread/network calls: GoogleSheetsStore.__init__ requires live credentials,
# so instances are built with __new__ and given mock/fake worksheets that
# implement just the gspread surface each method touches
# (get_all_records/append_row/row_values). No network access required.


def _make_store(stock_ws=None, reorder_ws=None, movements_ws=None, leads_ws=None):
    store = GoogleSheetsStore.__new__(GoogleSheetsStore)
    store._gspread = MagicMock()
    store._spreadsheet = MagicMock()
    store._lock = threading.Lock()
    store._leads_lock = threading.Lock()
    store._stock_ws = stock_ws if stock_ws is not None else MagicMock()
    store._reorder_ws = reorder_ws if reorder_ws is not None else MagicMock()
    store._movements_ws = movements_ws if movements_ws is not None else MagicMock()
    store._leads_ws = leads_ws if leads_ws is not None else MagicMock()
    return store


# ---------------------------------------------------------------------------
# Fix 5: header validation on an existing Stock worksheet
# ---------------------------------------------------------------------------


def test_validate_stock_headers_raises_clear_error_on_mismatch():
    ws = MagicMock()
    ws.row_values.return_value = ["Product", "Colour", "Shop A", "Shop B"]  # old demo schema
    store = _make_store(stock_ws=ws)

    with pytest.raises(SheetsAPIError) as exc_info:
        store._validate_stock_headers()

    message = str(exc_info.value)
    assert "headers" in message.lower()
    assert "migration" in message.lower()


def test_validate_stock_headers_passes_when_matching():
    ws = MagicMock()
    ws.row_values.return_value = list(STOCK_HEADERS)
    store = _make_store(stock_ws=ws)

    store._validate_stock_headers()  # should not raise


# ---------------------------------------------------------------------------
# Fix 4: defensive access for missing shop keys
# ---------------------------------------------------------------------------


def test_get_stock_defaults_missing_shop_key_to_zero():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        # A legacy/partial row missing the "R3" column entirely.
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 5, "R2-ALAM": 3}
    ]
    store = _make_store(stock_ws=ws)

    row = store.get_stock("Phoenix 0.8", "Royal Blue")

    assert row == {"R1-KELTRON": 5, "R2-ALAM": 3, "R3": 0}


def test_get_all_stock_defaults_missing_shop_key_to_zero():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 5}
    ]
    store = _make_store(stock_ws=ws)

    rows = store.get_all_stock()

    assert rows == [
        {"product": "Phoenix 0.8", "variant": "Royal Blue", "R1-KELTRON": 5, "R2-ALAM": 0, "R3": 0}
    ]


def test_list_low_stock_defaults_missing_shop_key_to_zero():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 5}
    ]
    reorder_ws = MagicMock()
    store = _make_store(stock_ws=ws, reorder_ws=reorder_ws)

    low = store.list_low_stock(20)

    assert len(low) == 1
    assert low[0]["total"] == 5  # 5 + 0 (R2-ALAM) + 0 (R3), not a KeyError


# ---------------------------------------------------------------------------
# Fix 1: case-insensitive duplicate detection
# ---------------------------------------------------------------------------


def test_seed_item_rejects_case_insensitive_duplicate():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 0, "R2-ALAM": 0, "R3": 0}
    ]
    store = _make_store(stock_ws=ws)

    created = store.seed_item("Phoenix 0.8", "royal blue")

    assert created is False
    ws.append_row.assert_not_called()


def test_seed_item_allows_new_variant_when_no_case_insensitive_match():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 0, "R2-ALAM": 0, "R3": 0}
    ]
    store = _make_store(stock_ws=ws)

    created = store.seed_item("Phoenix 0.8", "Emerald Green")

    assert created is True
    ws.append_row.assert_called_once_with(["Phoenix 0.8", "Emerald Green", 0, 0, 0])


# ---------------------------------------------------------------------------
# Fix 2: locking around seed_item's check-then-act
# ---------------------------------------------------------------------------


def test_seed_item_locks_check_then_act_against_concurrent_duplicate_add():
    """Two concurrent seed_item() calls for the same (product, variant) must
    not both pass the "doesn't exist yet" check and both append - the
    check-then-act has to happen under self._lock, the same as
    update_stock() already does, or a race can create duplicate rows on the
    real Sheet."""

    class FakeStockWorksheet:
        def __init__(self):
            self._records = []
            self.append_calls = 0

        def get_all_records(self):
            # Simulate latency between the read and the write so a race is
            # actually exercised if the check-then-act isn't locked.
            time.sleep(0.05)
            return list(self._records)

        def append_row(self, row):
            self.append_calls += 1
            self._records.append(
                {"Product": row[0], "Variant": row[1], "R1-KELTRON": 0, "R2-ALAM": 0, "R3": 0}
            )

    ws = FakeStockWorksheet()
    store = _make_store(stock_ws=ws)

    results = []

    def worker():
        results.append(store.seed_item("Phoenix 0.8", "Royal Blue"))

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count(True) == 1
    assert ws.append_calls == 1


# ---------------------------------------------------------------------------
# Movement log - log_movement / list_movements (InMemoryStore)
# ---------------------------------------------------------------------------


def test_in_memory_log_movement_and_list_movements_round_trip():
    store = InMemoryStore()
    store.seed_item("Phoenix 0.8", "Royal Blue")

    store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 10, 10, "invoice #42")

    movements = store.list_movements()
    assert len(movements) == 1
    entry = movements[0]
    assert entry["product"] == "Phoenix 0.8"
    assert entry["variant"] == "Royal Blue"
    assert entry["shop"] == "R1-KELTRON"
    assert entry["type"] == "add"
    assert entry["quantity"] == 10
    assert entry["balance"] == 10
    assert entry["remarks"] == "invoice #42"
    assert entry["timestamp"]  # non-empty ISO 8601 timestamp
    assert entry["timestamp"].endswith("+05:30")  # IST offset


def test_in_memory_log_movement_defaults_remarks_to_empty_string():
    store = InMemoryStore()
    store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "sell", 5, 0)

    movements = store.list_movements()
    assert movements[0]["remarks"] == ""


def test_in_memory_list_movements_returns_entries_in_append_order():
    store = InMemoryStore()
    store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 10, 10)
    store.log_movement("Phoenix 0.8", "Royal Blue", "R2-ALAM", "sell", 3, 7)

    movements = store.list_movements()
    assert [m["type"] for m in movements] == ["add", "sell"]


# ---------------------------------------------------------------------------
# Movement log - log_movement / list_movements (GoogleSheetsStore)
# ---------------------------------------------------------------------------


def test_google_log_movement_appends_row_with_expected_columns():
    ws = MagicMock()
    store = _make_store(movements_ws=ws)

    store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 10, 25, "invoice #42")

    ws.append_row.assert_called_once()
    (row,) = ws.append_row.call_args[0]
    # [timestamp, product, variant, shop, type, quantity, balance, remarks]
    assert row[1:] == ["Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 10, 25, "invoice #42"]
    assert row[0]  # non-empty timestamp
    assert row[0].endswith("+05:30")  # IST offset


def test_google_log_movement_defaults_remarks_to_empty_string():
    ws = MagicMock()
    store = _make_store(movements_ws=ws)

    store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "sell", 5, 0)

    (row,) = ws.append_row.call_args[0]
    assert row[-1] == ""


def test_google_list_movements_maps_records_to_expected_shape():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {
            "Timestamp": "2026-08-16T10:00:00+05:30",
            "Product": "Phoenix 0.8",
            "Variant": "Royal Blue",
            "Shop": "R1-KELTRON",
            "Type": "add",
            "Quantity": 10,
            "Balance": 25,
            "Remarks": "invoice #42",
        }
    ]
    store = _make_store(movements_ws=ws)

    movements = store.list_movements()

    assert movements == [
        {
            "timestamp": "2026-08-16T10:00:00+05:30",
            "product": "Phoenix 0.8",
            "variant": "Royal Blue",
            "shop": "R1-KELTRON",
            "type": "add",
            "quantity": 10,
            "balance": 25,
            "remarks": "invoice #42",
        }
    ]


def test_google_list_movements_returns_entries_in_append_order():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {
            "Timestamp": "2026-08-16T10:00:00+05:30",
            "Product": "Phoenix 0.8",
            "Variant": "Royal Blue",
            "Shop": "R1-KELTRON",
            "Type": "add",
            "Quantity": 10,
            "Balance": 10,
            "Remarks": "",
        },
        {
            "Timestamp": "2026-08-16T10:05:00+05:30",
            "Product": "Phoenix 0.8",
            "Variant": "Royal Blue",
            "Shop": "R2-ALAM",
            "Type": "sell",
            "Quantity": 3,
            "Balance": 7,
            "Remarks": "",
        },
    ]
    store = _make_store(movements_ws=ws)

    movements = store.list_movements()

    assert [m["type"] for m in movements] == ["add", "sell"]


def test_google_log_movement_failure_does_not_affect_already_applied_update_stock():
    """Per the spec's fire-and-forget design: log_movement can fail on its own
    without touching the stock update that already succeeded. This exercises
    the two calls independently at the store level - update_stock's result
    is unaffected by a subsequent log_movement raising."""
    stock_ws = MagicMock()
    stock_ws.get_all_records.return_value = [
        {"Product": "Phoenix 0.8", "Variant": "Royal Blue", "R1-KELTRON": 5, "R2-ALAM": 0, "R3": 0}
    ]
    movements_ws = MagicMock()
    movements_ws.append_row.side_effect = Exception("sheets API error")
    store = _make_store(stock_ws=stock_ws, movements_ws=movements_ws)

    new_qty = store.update_stock("Phoenix 0.8", "Royal Blue", "R1-KELTRON", 5)
    assert new_qty == 10  # the update itself succeeded

    with pytest.raises(SheetsAPIError):
        store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 5, 10)

    # the stock update is unaffected by the log_movement failure
    assert new_qty == 10


# ---------------------------------------------------------------------------
# Movements worksheet header validation
# ---------------------------------------------------------------------------


def test_validate_movements_headers_raises_clear_error_on_mismatch():
    from sheets_client import MOVEMENTS_HEADERS

    ws = MagicMock()
    ws.row_values.return_value = ["Timestamp", "Product", "Variant", "Shop", "Type", "Quantity", "Remarks"]
    store = _make_store(movements_ws=ws)

    with pytest.raises(SheetsAPIError) as exc_info:
        store._validate_movements_headers()

    message = str(exc_info.value)
    assert "headers" in message.lower()
    assert "migration" in message.lower()


def test_validate_movements_headers_passes_when_matching():
    from sheets_client import MOVEMENTS_HEADERS

    ws = MagicMock()
    ws.row_values.return_value = list(MOVEMENTS_HEADERS)
    store = _make_store(movements_ws=ws)

    store._validate_movements_headers()  # should not raise


# ---------------------------------------------------------------------------
# Graceful startup when the Movements worksheet setup fails
# ---------------------------------------------------------------------------


def test_log_movement_raises_when_movements_worksheet_is_none():
    store = _make_store(movements_ws=None)
    store._movements_ws = None

    with pytest.raises(SheetsAPIError):
        store.log_movement("Phoenix 0.8", "Royal Blue", "R1-KELTRON", "add", 5, 5)


def test_list_movements_raises_when_movements_worksheet_is_none():
    store = _make_store(movements_ws=None)
    store._movements_ws = None

    with pytest.raises(SheetsAPIError):
        store.list_movements()


# ---------------------------------------------------------------------------
# Contact-form leads - log_contact / list_contacts (InMemoryStore)
# ---------------------------------------------------------------------------


def test_in_memory_log_contact_and_list_contacts_round_trip():
    store = InMemoryStore()

    store.log_contact("Ramesh Kumar", "9999999999", "Seat covers for a sedan")

    contacts = store.list_contacts()
    assert len(contacts) == 1
    entry = contacts[0]
    assert entry["name"] == "Ramesh Kumar"
    assert entry["phone"] == "9999999999"
    assert entry["requirements"] == "Seat covers for a sedan"
    assert entry["timestamp"]  # non-empty ISO 8601 timestamp
    assert entry["timestamp"].endswith("+05:30")  # IST offset


def test_in_memory_log_contact_defaults_requirements_to_empty_string():
    store = InMemoryStore()
    store.log_contact("Ramesh Kumar", "9999999999")

    contacts = store.list_contacts()
    assert contacts[0]["requirements"] == ""


def test_in_memory_list_contacts_returns_entries_in_append_order():
    store = InMemoryStore()
    store.log_contact("Ramesh Kumar", "9999999999")
    store.log_contact("Suresh Singh", "8888888888")

    contacts = store.list_contacts()
    assert [c["name"] for c in contacts] == ["Ramesh Kumar", "Suresh Singh"]


# ---------------------------------------------------------------------------
# Contact-form leads - log_contact / list_contacts (GoogleSheetsStore)
# ---------------------------------------------------------------------------


def test_google_log_contact_appends_row_with_expected_columns():
    ws = MagicMock()
    store = _make_store(leads_ws=ws)

    store.log_contact("Ramesh Kumar", "9999999999", "Seat covers for a sedan")

    ws.append_row.assert_called_once()
    (row,) = ws.append_row.call_args[0]
    # [timestamp, name, phone, requirements]
    assert row[1:] == ["Ramesh Kumar", "9999999999", "Seat covers for a sedan"]
    assert row[0]  # non-empty timestamp
    assert row[0].endswith("+05:30")  # IST offset


def test_google_log_contact_defaults_requirements_to_empty_string():
    ws = MagicMock()
    store = _make_store(leads_ws=ws)

    store.log_contact("Ramesh Kumar", "9999999999")

    (row,) = ws.append_row.call_args[0]
    assert row[-1] == ""


def test_google_list_contacts_maps_records_to_expected_shape():
    ws = MagicMock()
    ws.get_all_records.return_value = [
        {
            "Timestamp": "2026-08-21T10:00:00+05:30",
            "Name": "Ramesh Kumar",
            "Phone": "9999999999",
            "Requirements": "Seat covers for a sedan",
        }
    ]
    store = _make_store(leads_ws=ws)

    contacts = store.list_contacts()

    assert contacts == [
        {
            "timestamp": "2026-08-21T10:00:00+05:30",
            "name": "Ramesh Kumar",
            "phone": "9999999999",
            "requirements": "Seat covers for a sedan",
        }
    ]


def test_google_log_contact_raises_when_append_fails():
    """Per spec Design Notes: unlike log_movement, a contact submission must
    visibly fail - log_contact raises a SheetsAPIError the caller cannot
    ignore (app.py's /contact route does not swallow this, unlike ledger.py's
    fire-and-forget log_movement call)."""
    ws = MagicMock()
    ws.append_row.side_effect = Exception("sheets API error")
    store = _make_store(leads_ws=ws)

    with pytest.raises(SheetsAPIError):
        store.log_contact("Ramesh Kumar", "9999999999")


# ---------------------------------------------------------------------------
# Leads worksheet header validation
# ---------------------------------------------------------------------------


def test_validate_leads_headers_raises_clear_error_on_mismatch():
    from sheets_client import LEADS_HEADERS

    ws = MagicMock()
    ws.row_values.return_value = ["Timestamp", "Name", "Phone"]
    store = _make_store(leads_ws=ws)

    with pytest.raises(SheetsAPIError) as exc_info:
        store._validate_leads_headers()

    message = str(exc_info.value)
    assert "headers" in message.lower()


def test_validate_leads_headers_passes_when_matching():
    from sheets_client import LEADS_HEADERS

    ws = MagicMock()
    ws.row_values.return_value = list(LEADS_HEADERS)
    store = _make_store(leads_ws=ws)

    store._validate_leads_headers()  # should not raise


# ---------------------------------------------------------------------------
# Graceful startup when the Leads worksheet setup fails
# ---------------------------------------------------------------------------


def test_log_contact_raises_when_leads_worksheet_is_none():
    store = _make_store(leads_ws=None)
    store._leads_ws = None

    with pytest.raises(SheetsAPIError):
        store.log_contact("Ramesh Kumar", "9999999999")


def test_list_contacts_raises_when_leads_worksheet_is_none():
    store = _make_store(leads_ws=None)
    store._leads_ws = None

    with pytest.raises(SheetsAPIError):
        store.list_contacts()
