"""Read-only analytics computed from the movement log + current stock, for the
`/analytics` dashboard.

Transport-agnostic on purpose (per spec Boundaries) - this module never
imports Flask or gspread directly, same as ledger.py/bulk_entry.py. It only
ever reads the plain dicts returned by `store.list_movements()` /
`store.get_all_stock()` (see sheets_client.py for their exact shapes) - no
new storage, no stock-mutation logic touched.

All three rankings are all-time totals/aggregates - no time-window filtering
in this pass (per spec Boundaries: "Never: Time-windowed/velocity metrics").
"""

import datetime
from typing import Dict, List, Optional, Tuple

DEFAULT_LIMIT = 10


def _clean_str(value) -> str:
    """Normalize a product/variant cell to a whitespace-trimmed string for use
    in matching logic. Returns "" for None/non-str/blank-after-strip, which
    callers treat as "missing" for identity purposes."""
    if not isinstance(value, str):
        return ""
    return value.strip()


def _match_key(product, variant) -> Optional[Tuple[str, str]]:
    """Case-insensitive, whitespace-trimmed matching key for (product,
    variant), or None if either half is missing/empty - a valid item
    identity requires *both* product and variant, not just one. Matches
    ledger.resolve_item's precedent of case-insensitive variant matching, so
    a stock row and its movement history line up even if casing/whitespace
    differs between the two (e.g. a hand-edited Sheets cell). This key is for
    grouping/matching only - callers should keep the raw stored value for
    display."""
    product_clean = _clean_str(product)
    variant_clean = _clean_str(variant)
    if not product_clean or not variant_clean:
        return None
    return (product_clean.lower(), variant_clean.lower())


def _as_float(value) -> float:
    """Movement quantities/stock levels come back from the store as whatever
    type the backend hands us (int/float from InMemoryStore, possibly str
    from a Sheets cell) - normalize defensively rather than let one odd cell
    crash the whole page."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _sum_by_type(movements: List[Dict], movement_type: str, limit: int) -> List[Dict]:
    """Group movements by (product, variant), summing `quantity` for entries
    whose `type` matches `movement_type` (case-insensitively - the codebase
    only ever writes "add"/"sell", but a hand-edited sheet could differ in
    casing), sorted descending by total. Negative quantities (e.g. a hand-
    entered correction) are clamped to 0 before summing so a single bad row
    can't produce a negative ranking total. Ties are broken by (product,
    variant) so ordering is stable and reproducible rather than depending on
    dict/insertion order (per the spec's tie-handling requirement: "both
    shown, stable order")."""
    limit = max(0, limit)
    target_type = movement_type.strip().lower()
    totals: Dict[Tuple[str, str], float] = {}
    display: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for entry in movements:
        entry_type = entry.get("type")
        if not isinstance(entry_type, str) or entry_type.strip().lower() != target_type:
            continue
        key = _match_key(entry.get("product"), entry.get("variant"))
        if key is None:
            continue
        totals[key] = totals.get(key, 0.0) + max(0.0, _as_float(entry.get("quantity")))
        display.setdefault(key, (entry.get("product"), entry.get("variant")))

    ranked = sorted(
        totals.items(),
        key=lambda kv: (-kv[1], display[kv[0]][0], display[kv[0]][1]),
    )
    return [
        {"product": display[key][0], "variant": display[key][1], "total": total}
        for key, total in ranked[:limit]
    ]


def top_received(movements: List[Dict], limit: int = DEFAULT_LIMIT) -> List[Dict]:
    """Top items by total "add" quantity, all-time. Each result dict has
    product/variant/total."""
    return _sum_by_type(movements, "add", limit)


def top_selling(movements: List[Dict], limit: int = DEFAULT_LIMIT) -> List[Dict]:
    """Top items by total "sell" quantity, all-time. Each result dict has
    product/variant/total."""
    return _sum_by_type(movements, "sell", limit)


def _parse_timestamp(raw) -> Optional[datetime.datetime]:
    """Movement timestamps are written as IST ISO-8601 strings by
    ledger.py/sheets_client.py (see sheets_client._ist_timestamp). Parse
    defensively - a malformed/missing cell shouldn't crash the whole ranking,
    it should just be treated as "no usable timestamp" for that entry."""
    if not raw or not isinstance(raw, str):
        return None
    try:
        return datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None


def longest_in_stock(stock: List[Dict], movements: List[Dict], limit: int = DEFAULT_LIMIT) -> List[Dict]:
    """Items with current combined stock > 0, ranked by days since their most
    recent movement (add or sell) - most idle first. An approximation using
    aggregate history (per spec Design Notes), not true per-roll FIFO aging.

    `stock` is `store.get_all_stock()`'s return shape: one dict per item with
    "product"/"variant" plus one numeric key per shop. Combined stock is
    summed across every non-product/variant key, so this doesn't need to know
    the shop names (ledger.SHOPS) to work.

    Items with no combined stock (<= 0), or with stock but no parseable
    movement history at all, are excluded - "days since last movement" is
    undefined for them. A stock row is matched to its movement history by
    (product, variant) trimmed/lower-cased (see `_match_key`), so a
    casing/whitespace difference between the two can't silently drop a real
    item; the displayed product/variant is still whatever was actually
    stored, not the lower-cased matching key. Negative per-shop stock values
    are clamped to 0 before summing so one bad cell can't offset other
    shops' totals.
    """
    limit = max(0, limit)
    current_stock: Dict[Tuple[str, str], float] = {}
    display: Dict[Tuple[str, str], Tuple[str, str]] = {}
    for row in stock:
        key = _match_key(row.get("product"), row.get("variant"))
        if key is None:
            continue
        total = sum(
            max(0.0, _as_float(value))
            for field, value in row.items()
            if field not in ("product", "variant")
        )
        current_stock[key] = current_stock.get(key, 0.0) + total
        display.setdefault(key, (row.get("product"), row.get("variant")))

    in_stock_keys = {key for key, total in current_stock.items() if total > 0}
    if not in_stock_keys:
        return []

    last_movement: Dict[Tuple[str, str], datetime.datetime] = {}
    for entry in movements:
        key = _match_key(entry.get("product"), entry.get("variant"))
        if key is None or key not in in_stock_keys:
            continue
        timestamp = _parse_timestamp(entry.get("timestamp"))
        if timestamp is None:
            continue
        # Two successfully-parsed timestamps can still differ in shape (one
        # tz-aware, one naive - e.g. from hand-edited data), and comparing
        # aware to naive raises TypeError. Normalize every parsed timestamp
        # to naive (strip tzinfo) right away so all comparisons below are
        # naive-to-naive and can't raise.
        if timestamp.tzinfo is not None:
            timestamp = timestamp.replace(tzinfo=None)
        if key not in last_movement or timestamp > last_movement[key]:
            last_movement[key] = timestamp

    if not last_movement:
        return []

    now_naive = datetime.datetime.now()

    ranked = []
    for key, timestamp in last_movement.items():
        days_since = (now_naive - timestamp).total_seconds() / 86400
        ranked.append((key, days_since))

    ranked.sort(key=lambda kv: (-kv[1], display[kv[0]][0], display[kv[0]][1]))
    return [
        {"product": display[key][0], "variant": display[key][1], "days_since_last_movement": days_since}
        for key, days_since in ranked[:limit]
    ]
