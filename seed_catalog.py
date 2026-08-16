"""Empty-store bootstrap.

The real catalog (5 products x 3 shops, ~10-15 actual (product, variant)
items) is no longer bulk pre-seeded - the owner adds each real item by hand
via the /catalog "Add Item" page as they go (see spec Intent: "Only ~10-15
real items exist total, and the owner will add them by hand -- no bulk
pre-seeding needed"). A fresh Sheet (or a fresh InMemoryStore) simply starts
with zero catalog rows.

`seed(store)` is kept as a no-op bootstrap hook (rather than removed outright)
so callers - app.py's in-memory dev fallback, and any script/test that wants
an explicitly-initialized-but-empty store - have a single, stable place to
call. It intentionally creates nothing.

Usage:
    python seed_catalog.py
"""

from typing import Tuple

from sheets_client import StockStore


def seed(store: StockStore) -> Tuple[int, int]:
    """No-op bootstrap: the catalog starts empty, so there is nothing to
    pre-seed. Returns (created, skipped) = (0, 0) for interface stability
    with the pre-restructure bulk-seeding version of this function."""
    return 0, 0


def main():
    print(
        "Catalog starts empty - there is nothing to bulk-seed. Add real "
        "items one at a time via the /catalog page once the app is running."
    )


if __name__ == "__main__":
    main()
