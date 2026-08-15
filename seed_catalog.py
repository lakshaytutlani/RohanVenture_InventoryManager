"""One-time seed of the fixed catalog (10 products x 15 colours, 2 shops) at 0
stock. Idempotent: re-running skips rows that already exist, so it's safe to
run again after a partial failure or just to double-check the sheet.

Usage:
    python seed_catalog.py
"""

import os

from dotenv import load_dotenv

import ledger
from sheets_client import GoogleSheetsStore, StockStore

load_dotenv()


def seed(store: StockStore):
    """Seed every (product, colour) combination into `store`. Returns
    (created, skipped) counts. Works against any StockStore implementation."""
    created = 0
    skipped = 0
    for product in ledger.PRODUCTS:
        for colour in ledger.COLOURS:
            if store.seed_item(product, colour):
                created += 1
            else:
                skipped += 1
    return created, skipped


def main():
    sheet_id = os.environ.get("GOOGLE_SHEET_ID")
    credentials_path = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_PATH")
    if not sheet_id or not credentials_path:
        raise SystemExit(
            "GOOGLE_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON_PATH must be set "
            "(copy .env.example to .env and fill them in) - see README.md."
        )

    store = GoogleSheetsStore(sheet_id=sheet_id, credentials_path=credentials_path)
    created, skipped = seed(store)
    total_items = len(ledger.PRODUCTS) * len(ledger.COLOURS)
    print(
        f"Seeded {created} new item(s), skipped {skipped} already-existing "
        f"item(s) ({total_items} total items x {len(ledger.SHOPS)} shops)."
    )


if __name__ == "__main__":
    main()
