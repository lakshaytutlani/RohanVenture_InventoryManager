"""gspread wrapper for the shared Google Sheet stock ledger.

`ledger.py` never talks to gspread (or the network) directly - it only calls
methods on a `StockStore`. Two implementations exist:

- `GoogleSheetsStore`: the real thing, backed by a Google Sheet via gspread +
  a service account (see README.md for setup).
- `InMemoryStore`: a drop-in, dependency-free stand-in with the exact same
  interface, used by tests and local dev when no Google credentials are
  configured. This is what makes `tests/test_ledger.py` runnable without any
  live credentials or network access.

Sheet layout (created automatically by GoogleSheetsStore if missing):
- "Stock" tab: Product | Colour | Shop A | Shop B
- "Reorder" tab: Product | Colour | Total | Threshold  (rewritten whenever
  list_low_stock() is called, so the owner can eyeball/edit it directly)
"""

import os
import threading
from typing import Dict, List, Optional, Tuple

STOCK_WORKSHEET = "Stock"
REORDER_WORKSHEET = "Reorder"
STOCK_HEADERS = ["Product", "Colour", "Shop A", "Shop B"]
REORDER_HEADERS = ["Product", "Colour", "Total", "Threshold"]


class SheetsAPIError(Exception):
    """Raised when a live call to Google Sheets fails (network hiccup, expired
    credentials, API quota, etc). Kept as a plain Exception subclass (not a
    gspread type) so callers - including ledger.py, which per the spec's
    transport-agnostic boundary never imports gspread - can catch it without
    needing to know anything about gspread internals."""


class StockStore:
    """Interface both GoogleSheetsStore and InMemoryStore implement. ledger.py
    (and anything else) should only ever depend on this shape, never on gspread
    or Google credentials directly."""

    def seed_item(self, product: str, colour: str) -> bool:
        """Create a row for (product, colour) at 0/0 if it doesn't exist yet.
        Returns True if created, False if it already existed (idempotent)."""
        raise NotImplementedError

    def get_stock(self, product: str, colour: str) -> Optional[Dict[str, int]]:
        """Return {"Shop A": int, "Shop B": int} or None if not seeded."""
        raise NotImplementedError

    def get_all_stock(self) -> List[Dict]:
        raise NotImplementedError

    def update_stock(self, product: str, colour: str, shop: str, delta: float) -> float:
        """Atomically apply delta to (product, colour, shop). Raises ValueError
        if the result would go negative (no partial deduction), KeyError if the
        item was never seeded. Returns the new quantity."""
        raise NotImplementedError

    def list_low_stock(self, threshold: float) -> List[Dict]:
        """Return items whose total (Shop A + Shop B) is below `threshold`."""
        raise NotImplementedError


class InMemoryStore(StockStore):
    """In-memory stand-in for the Google Sheet - same method signatures as
    GoogleSheetsStore, no network or credentials required. Used by tests and by
    app.py as an automatic local-dev fallback when Sheets isn't configured."""

    def __init__(self):
        self._rows: Dict[Tuple[str, str], Dict[str, float]] = {}
        self._lock = threading.Lock()

    def seed_item(self, product: str, colour: str) -> bool:
        key = (product, colour)
        with self._lock:
            if key in self._rows:
                return False
            self._rows[key] = {"Shop A": 0, "Shop B": 0}
            return True

    def get_stock(self, product: str, colour: str) -> Optional[Dict[str, float]]:
        row = self._rows.get((product, colour))
        return dict(row) if row is not None else None

    def get_all_stock(self) -> List[Dict]:
        return [
            {"product": p, "colour": c, "Shop A": qty["Shop A"], "Shop B": qty["Shop B"]}
            for (p, c), qty in self._rows.items()
        ]

    def update_stock(self, product: str, colour: str, shop: str, delta: float) -> float:
        with self._lock:
            key = (product, colour)
            if key not in self._rows:
                raise KeyError(f"{product}/{colour} not seeded")
            new_qty = self._rows[key][shop] + delta
            if new_qty < 0:
                raise ValueError("insufficient stock")
            self._rows[key][shop] = new_qty
            return new_qty

    def list_low_stock(self, threshold: float) -> List[Dict]:
        result = []
        for (p, c), qty in self._rows.items():
            total = qty["Shop A"] + qty["Shop B"]
            if total < threshold:
                result.append({"product": p, "colour": c, "total": total, "threshold": threshold})
        return result


class GoogleSheetsStore(StockStore):
    """Real gspread-backed store. Requires GOOGLE_SHEET_ID and a service
    account JSON key (GOOGLE_SERVICE_ACCOUNT_JSON_PATH) - see README.md."""

    def __init__(self, sheet_id: Optional[str] = None, credentials_path: Optional[str] = None):
        import gspread
        from google.oauth2.service_account import Credentials

        self._gspread = gspread
        sheet_id = sheet_id or os.environ["GOOGLE_SHEET_ID"]
        credentials_path = credentials_path or os.environ["GOOGLE_SERVICE_ACCOUNT_JSON_PATH"]
        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        creds = Credentials.from_service_account_file(credentials_path, scopes=scopes)
        client = gspread.authorize(creds)
        self._spreadsheet = client.open_by_key(sheet_id)
        self._stock_ws = self._get_or_create_worksheet(STOCK_WORKSHEET, STOCK_HEADERS)
        self._reorder_ws = self._get_or_create_worksheet(REORDER_WORKSHEET, REORDER_HEADERS)
        self._lock = threading.Lock()

    def _get_or_create_worksheet(self, title: str, headers: List[str]):
        try:
            try:
                ws = self._spreadsheet.worksheet(title)
            except self._gspread.exceptions.WorksheetNotFound:
                ws = self._spreadsheet.add_worksheet(title=title, rows=1000, cols=max(len(headers), 4))
                ws.append_row(headers)
            return ws
        except self._gspread.exceptions.WorksheetNotFound:
            raise
        except Exception as exc:
            raise SheetsAPIError(f"Could not set up the '{title}' sheet tab: {exc}") from exc

    def _find_row(self, product: str, colour: str):
        try:
            records = self._stock_ws.get_all_records()
        except Exception as exc:
            raise SheetsAPIError(f"Could not read the stock sheet: {exc}") from exc
        for idx, row in enumerate(records, start=2):  # row 1 is the header
            if row.get("Product") == product and row.get("Colour") == colour:
                return idx, row
        return None, None

    def seed_item(self, product: str, colour: str) -> bool:
        _, row = self._find_row(product, colour)
        if row is not None:
            return False
        try:
            self._stock_ws.append_row([product, colour, 0, 0])
        except Exception as exc:
            raise SheetsAPIError(f"Could not add {product}/{colour} to the stock sheet: {exc}") from exc
        return True

    def get_stock(self, product: str, colour: str) -> Optional[Dict[str, float]]:
        _, row = self._find_row(product, colour)
        if row is None:
            return None
        return {"Shop A": row["Shop A"], "Shop B": row["Shop B"]}

    def get_all_stock(self) -> List[Dict]:
        try:
            records = self._stock_ws.get_all_records()
        except Exception as exc:
            raise SheetsAPIError(f"Could not read the stock sheet: {exc}") from exc
        return [
            {"product": r["Product"], "colour": r["Colour"], "Shop A": r["Shop A"], "Shop B": r["Shop B"]}
            for r in records
        ]

    def update_stock(self, product: str, colour: str, shop: str, delta: float) -> float:
        with self._lock:
            idx, row = self._find_row(product, colour)
            if row is None:
                raise KeyError(f"{product}/{colour} not seeded")
            new_qty = row[shop] + delta
            if new_qty < 0:
                raise ValueError("insufficient stock")
            col = STOCK_HEADERS.index(shop) + 1  # gspread columns are 1-indexed
            try:
                self._stock_ws.update_cell(idx, col, new_qty)
            except Exception as exc:
                raise SheetsAPIError(f"Could not update the stock sheet: {exc}") from exc
            return new_qty

    def list_low_stock(self, threshold: float) -> List[Dict]:
        low = []
        for row in self.get_all_stock():
            total = row["Shop A"] + row["Shop B"]
            if total < threshold:
                low.append({"product": row["product"], "colour": row["colour"], "total": total, "threshold": threshold})
        self._sync_reorder_tab(low)
        return low

    def _sync_reorder_tab(self, low_items: List[Dict]) -> None:
        """Rewrite the Reorder tab in one batch write (one clear + one update
        call) instead of clear() + an append_row() per row, so a mid-write
        failure can't leave the tab half-populated, and so a sync only costs a
        couple of API calls no matter how many items are low."""
        rows = [REORDER_HEADERS] + [
            [item["product"], item["colour"], item["total"], item["threshold"]] for item in low_items
        ]
        try:
            self._reorder_ws.clear()
            self._reorder_ws.update(values=rows, range_name="A1")
        except Exception as exc:
            raise SheetsAPIError(f"Could not update the reorder sheet: {exc}") from exc
