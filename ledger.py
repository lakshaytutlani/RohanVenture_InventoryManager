"""Stock ledger: validates and applies commands against the shared stock store.

Transport-agnostic on purpose (per spec Boundaries: "parser/ledger logic has no
Flask/HTTP dependency") - this module never imports Flask or gspread directly. It
is handed a `Command` (see parser.py) and a `store` object that implements the
`sheets_client.StockStore` interface (either the real `GoogleSheetsStore` or the
test-friendly `InMemoryStore`), and enforces every stock business rule in one
place: catalog membership, sufficient-stock checks, atomic apply, low-stock flags.
"""

import difflib
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Real catalog: 8 fixed product names across 3 real shops. Catalog membership
# (which (product, variant) pairs actually exist) is dynamic - read from the
# store at call time via resolve_item()/close_matches() below - never a
# hardcoded list. The catalog starts empty; items are added by hand via the
# /catalog "Add Item" page (app.py -> store.seed_item).
# ---------------------------------------------------------------------------

PRODUCTS: List[str] = [
    "Phoenix 0.8",
    "Mayur E60 0.8",
    "Polynova Sakka",
    "BMD roof",
    "BUS Print",
    "Matting",
    "Mangolian",
    "Polynova Nappa",
]

# Sorted longest-first so prefix/suffix matching in resolve_item() always
# tries the more specific name first (verified none of these eight overlap as
# substrings of one another, but this keeps the matching order well-defined
# if the list grows further).
_PRODUCTS_BY_LENGTH = sorted(PRODUCTS, key=len, reverse=True)

SHOPS: List[str] = ["R1-KELTRON", "R2-ALAM", "R3"]

DEFAULT_LOW_STOCK_THRESHOLD = 20

_STORE_ERROR_MSG = (
    "Sorry, I couldn't reach the stock sheet just now. Nothing was changed - "
    "please try again in a moment."
)

_UNPARSEABLE_MSG = (
    'Sorry, I didn\'t understand that. Try:\n'
    '  "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"\n'
    '  "add 20m Royal Blue Phoenix 0.8, R2-ALAM"\n'
    '  "stock Royal Blue Phoenix 0.8"'
)


@dataclass
class Result:
    """Outcome of applying a command: whether it succeeded, the reply text to
    show in chat, and any structured data (useful for tests / future callers)."""

    ok: bool
    message: str
    data: Optional[dict] = None


def resolve_item(
    item_text: Optional[str], store, rows: Optional[List[Dict]] = None
) -> Optional[Tuple[str, str]]:
    """Resolve a raw item description (e.g. "Royal Blue Phoenix 0.8") into a
    canonical (product, variant) pair.

    The 5 product names are a small, fixed vocabulary, so it's safe to match
    one of them as a prefix or suffix of the input text (case-insensitive),
    even with multi-word/alphanumeric names like "Mayur E60 0.8". Whatever
    text remains after stripping the matched product name is the variant -
    it's validated against that product's *live* rows in `store` (catalog
    membership is dynamic, never hardcoded), case-insensitively, and the
    canonical variant casing on file is returned.

    For each of the 5 known product names, BOTH the prefix-derived and the
    suffix-derived remainder are tried against that product's live variants
    (not just whichever ordering is found first) before moving on to the
    next product - a product name can validly appear as a prefix in one
    message and a suffix in another, and giving up after the first ordering
    that happens to produce a non-empty-but-invalid remainder would silently
    reject a resolvable item.

    `rows` lets a caller that already fetched `store.get_all_stock()` (e.g.
    `apply_command`) hand the rows in directly instead of triggering a second
    full-sheet read - pass None to have this function fetch them itself.

    Returns None if the text doesn't confidently match a catalog item (either
    no known product name is found, or no remainder ordering matches an
    existing variant for that product).
    """
    if not item_text:
        return None
    text = item_text.strip()
    if not text:
        return None
    lower = text.lower()

    if rows is None:
        try:
            rows = store.get_all_stock()
        except Exception:
            # Let the store failure propagate - callers (apply_command) are
            # responsible for translating this into the "couldn't reach the
            # stock sheet" message, same as every other store call.
            raise

    for product in _PRODUCTS_BY_LENGTH:
        p_lower = product.lower()
        candidates = []

        if lower.startswith(p_lower):
            candidate = text[len(product):].strip()
            if candidate:
                candidates.append(candidate)

        if lower.endswith(p_lower):
            candidate = text[: len(text) - len(product)].strip()
            if candidate:
                candidates.append(candidate)

        if not candidates:
            continue

        variant_lookup = {
            row["variant"].lower(): row["variant"]
            for row in rows
            if row["product"] == product
        }
        for candidate in candidates:
            match = variant_lookup.get(candidate.lower())
            if match is not None:
                return product, match

    return None


def close_matches(
    item_text: str, store, limit: int = 3, rows: Optional[List[Dict]] = None
) -> List[str]:
    """Suggest existing catalog items close to an unrecognized item
    description, so the "not in catalog" reply can point staff at what they
    probably meant. Only ever suggests items that actually exist in the
    store right now (per the I/O matrix: "Suggests close matches from
    existing catalog if any") - there's no fixed variant vocabulary to
    suggest against any more.

    `rows` lets a caller that already fetched `store.get_all_stock()` hand
    the rows in directly instead of triggering a second full-sheet read -
    pass None to have this function fetch them itself."""
    query = (item_text or "").strip().lower()
    if not query:
        return []
    if rows is None:
        try:
            rows = store.get_all_stock()
        except Exception:
            return []
    names = [f"{row['product']} {row['variant']}" for row in rows]
    lower_to_name = {n.lower(): n for n in names}
    matches = difflib.get_close_matches(query, list(lower_to_name.keys()), n=limit, cutoff=0.4)
    return [lower_to_name[m] for m in matches]


def _not_in_catalog_message(item_text: str, store, rows: Optional[List[Dict]] = None) -> str:
    suggestions = close_matches(item_text, store, rows=rows)
    msg = f'"{item_text}" isn\'t in our catalog.'
    if suggestions:
        msg += " Did you mean: " + ", ".join(suggestions) + "?"
    return msg


def apply_command(
    command, store, threshold: int = DEFAULT_LOW_STOCK_THRESHOLD, comment: str = ""
) -> Result:
    """Validate and apply a parsed Command against `store`. This is the single
    place stock rules live: catalog membership, sufficient stock, atomic delta
    application, and low-stock flagging."""

    if command.type == "unknown":
        return Result(False, command.error or _UNPARSEABLE_MSG)

    try:
        rows = store.get_all_stock()
    except Exception:
        return Result(False, _STORE_ERROR_MSG)

    # `rows` is fetched exactly once here and handed to both resolve_item()
    # and (if needed) _not_in_catalog_message()/close_matches(), so a single
    # unresolved command triggers at most one store.get_all_stock() call
    # instead of two independent full-sheet reads.
    resolved = resolve_item(command.item_text, store, rows=rows)
    if resolved is None:
        return Result(False, _not_in_catalog_message(command.item_text or "", store, rows=rows))
    product, variant = resolved

    if command.type == "query":
        try:
            row = store.get_stock(product, variant)
        except Exception:
            return Result(False, _STORE_ERROR_MSG)
        if row is None:
            return Result(False, _not_in_catalog_message(command.item_text or "", store))
        total = sum(row[shop] for shop in SHOPS)
        per_shop = ", ".join(f"{shop}: {row[shop]}" for shop in SHOPS)
        return Result(
            True,
            f"{product} — {variant} — {per_shop}, Total: {total}",
            data={"product": product, "variant": variant, "stock": row, "total": total},
        )

    if command.type in ("sell", "add"):
        if command.shop not in SHOPS:
            return Result(False, f"Please specify a valid shop ({', '.join(SHOPS)}).")
        if command.quantity is None or command.quantity <= 0:
            return Result(False, "Please specify a positive quantity.")

        try:
            row = store.get_stock(product, variant)
        except Exception:
            return Result(False, _STORE_ERROR_MSG)
        if row is None:
            return Result(False, _not_in_catalog_message(command.item_text or "", store))

        if command.type == "sell":
            available = row[command.shop]
            if available < command.quantity:
                return Result(
                    False,
                    f"Not enough stock: only {available} of {product} — {variant} "
                    f"available at {command.shop} (asked for {command.quantity}).",
                    data={"available": available},
                )
            delta = -command.quantity
        else:
            delta = command.quantity

        try:
            new_qty = store.update_stock(product, variant, command.shop, delta)
        except ValueError:
            # Race with another update between the check above and now - the
            # store itself is the atomicity boundary, so no partial change
            # happened; surface the same "insufficient stock" style message.
            try:
                available = store.get_stock(product, variant)[command.shop]
            except Exception:
                return Result(False, _STORE_ERROR_MSG)
            return Result(
                False,
                f"Not enough stock: only {available} of {product} — {variant} "
                f"available at {command.shop} (asked for {command.quantity}).",
                data={"available": available},
            )
        except Exception:
            # Network hiccup, expired credentials, API error, etc. Nothing
            # was applied (the store call itself never completed a write),
            # so it's safe to report failure rather than guess at the result.
            return Result(False, _STORE_ERROR_MSG)

        # The write above already succeeded, so from here on a store failure
        # means we can't fully confirm/enrich the reply - never re-report the
        # change itself as failed once it has actually been applied.

        # Best-effort movement log, same "never undo/fail an already-applied
        # update over it" treatment as the low-stock check below - the stock
        # update is the source of truth, the log is a nice-to-have on top.
        try:
            store.log_movement(
                product, variant, command.shop, command.type, command.quantity, new_qty, comment
            )
        except Exception:
            pass

        verb = "Sold" if command.type == "sell" else "Added"
        try:
            updated_row = store.get_stock(product, variant)
            total = sum(updated_row[shop] for shop in SHOPS)
            msg = (
                f"{verb} {command.quantity:g} of {product} — {variant} at {command.shop}. "
                f"New balance: {new_qty:g} ({command.shop}), total {total:g}."
            )
        except Exception:
            # Couldn't read the total back to confirm, but the update itself
            # went through - report what we know for certain.
            total = None
            msg = (
                f"{verb} {command.quantity:g} of {product} — {variant} at {command.shop}. "
                f"New balance: {new_qty:g} ({command.shop}). "
                "(Couldn't fetch the combined total just now.)"
            )

        is_low = False
        if total is not None:
            try:
                low_items = store.list_low_stock(threshold)
                is_low = any(item["product"] == product and item["variant"] == variant for item in low_items)
            except Exception:
                # Low-stock/reorder sync is a nice-to-have on top of an
                # already-successful update - skip it rather than fail the
                # whole confirmation over it.
                is_low = False
            if is_low:
                msg += f" Low stock alert: total {total:g} is below the reorder threshold ({threshold})."

        return Result(
            True,
            msg,
            data={
                "product": product,
                "variant": variant,
                "shop": command.shop,
                "new_qty": new_qty,
                "total": total,
                "low_stock": is_low,
            },
        )

    return Result(False, _UNPARSEABLE_MSG)
