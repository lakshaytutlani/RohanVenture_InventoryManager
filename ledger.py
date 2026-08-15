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
# Fixed catalog: 10 products x 15 colours, seeded once by seed_catalog.py and
# never edited via chat for this pilot (catalog add/edit via chat is deferred).
# ---------------------------------------------------------------------------

PRODUCTS: List[str] = [
    "Velvet",
    "Suede Leatherette",
    "Matte Leatherette",
    "Glossy Leatherette",
    "Cotton Canvas",
    "Linen Blend",
    "Silk Satin",
    "Jacquard Brocade",
    "Faux Fur",
    "Chenille",
]

COLOURS: List[str] = [
    "Navy",
    "Maroon",
    "Beige",
    "Black",
    "White",
    "Grey",
    "Brown",
    "Gold",
    "Silver",
    "Red",
    "Green",
    "Blue",
    "Pink",
    "Mustard",
    "Ivory",
]

SHOPS: List[str] = ["Shop A", "Shop B"]

DEFAULT_LOW_STOCK_THRESHOLD = 20

_STORE_ERROR_MSG = (
    "Sorry, I couldn't reach the stock sheet just now. Nothing was changed - "
    "please try again in a moment."
)

_UNPARSEABLE_MSG = (
    'Sorry, I didn\'t understand that. Try:\n'
    '  "sell 5m navy velvet, Shop A"\n'
    '  "add 20m navy velvet, Shop B"\n'
    '  "stock navy velvet"'
)


@dataclass
class Result:
    """Outcome of applying a command: whether it succeeded, the reply text to
    show in chat, and any structured data (useful for tests / future callers)."""

    ok: bool
    message: str
    data: Optional[dict] = None


def resolve_item(item_text: Optional[str]) -> Optional[Tuple[str, str]]:
    """Resolve a raw item description (e.g. "navy velvet") into a canonical
    (product, colour) pair from the fixed catalog. Accepts "<colour> <product>"
    (the spec's example order) and falls back to "<product> <colour>". Returns
    None if the text doesn't confidently match a catalog item."""
    if not item_text:
        return None
    words = item_text.strip().split()
    if not words:
        return None

    colour_lookup = {c.lower(): c for c in COLOURS}
    product_lookup = {p.lower(): p for p in PRODUCTS}

    # colour-first: "navy velvet"
    first = words[0].lower()
    if first in colour_lookup:
        rest = " ".join(words[1:]).lower()
        if rest in product_lookup:
            return product_lookup[rest], colour_lookup[first]

    # product-first fallback: "velvet navy"
    last = words[-1].lower()
    if last in colour_lookup:
        rest = " ".join(words[:-1]).lower()
        if rest in product_lookup:
            return product_lookup[rest], colour_lookup[last]

    return None


def close_matches(item_text: str, limit: int = 3) -> List[str]:
    """Suggest catalog items close to an unrecognized item description, so the
    "unknown product/colour" reply can point staff at what they probably meant."""
    names = [f"{c} {p}" for p in PRODUCTS for c in COLOURS]
    query = (item_text or "").strip().lower()
    if not query:
        return []
    lower_to_name = {n.lower(): n for n in names}
    matches = difflib.get_close_matches(query, list(lower_to_name.keys()), n=limit, cutoff=0.4)
    return [lower_to_name[m] for m in matches]


def _not_in_catalog_message(item_text: str) -> str:
    suggestions = close_matches(item_text)
    msg = f'"{item_text}" isn\'t in our catalog.'
    if suggestions:
        msg += " Did you mean: " + ", ".join(suggestions) + "?"
    return msg


def apply_command(command, store, threshold: int = DEFAULT_LOW_STOCK_THRESHOLD) -> Result:
    """Validate and apply a parsed Command against `store`. This is the single
    place stock rules live: catalog membership, sufficient stock, atomic delta
    application, and low-stock flagging."""

    if command.type == "unknown":
        return Result(False, command.error or _UNPARSEABLE_MSG)

    resolved = resolve_item(command.item_text)
    if resolved is None:
        return Result(False, _not_in_catalog_message(command.item_text or ""))
    product, colour = resolved

    if command.type == "query":
        try:
            row = store.get_stock(product, colour)
        except Exception:
            return Result(False, _STORE_ERROR_MSG)
        if row is None:
            return Result(False, _not_in_catalog_message(command.item_text or ""))
        total = sum(row[shop] for shop in SHOPS)
        per_shop = ", ".join(f"{shop}: {row[shop]}" for shop in SHOPS)
        return Result(
            True,
            f"{colour} {product} — {per_shop}, Total: {total}",
            data={"product": product, "colour": colour, "stock": row, "total": total},
        )

    if command.type in ("sell", "add"):
        if command.shop not in SHOPS:
            return Result(False, f"Please specify a valid shop ({' or '.join(SHOPS)}).")
        if command.quantity is None or command.quantity <= 0:
            return Result(False, "Please specify a positive quantity.")

        try:
            row = store.get_stock(product, colour)
        except Exception:
            return Result(False, _STORE_ERROR_MSG)
        if row is None:
            return Result(False, _not_in_catalog_message(command.item_text or ""))

        if command.type == "sell":
            available = row[command.shop]
            if available < command.quantity:
                return Result(
                    False,
                    f"Not enough stock: only {available} of {colour} {product} "
                    f"available at {command.shop} (asked for {command.quantity}).",
                    data={"available": available},
                )
            delta = -command.quantity
        else:
            delta = command.quantity

        try:
            new_qty = store.update_stock(product, colour, command.shop, delta)
        except ValueError:
            # Race with another update between the check above and now - the
            # store itself is the atomicity boundary, so no partial change
            # happened; surface the same "insufficient stock" style message.
            try:
                available = store.get_stock(product, colour)[command.shop]
            except Exception:
                return Result(False, _STORE_ERROR_MSG)
            return Result(
                False,
                f"Not enough stock: only {available} of {colour} {product} "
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
        verb = "Sold" if command.type == "sell" else "Added"
        try:
            updated_row = store.get_stock(product, colour)
            total = sum(updated_row[shop] for shop in SHOPS)
            msg = (
                f"{verb} {command.quantity:g} of {colour} {product} at {command.shop}. "
                f"New balance: {new_qty:g} ({command.shop}), total {total:g}."
            )
        except Exception:
            # Couldn't read the total back to confirm, but the update itself
            # went through - report what we know for certain.
            total = None
            msg = (
                f"{verb} {command.quantity:g} of {colour} {product} at {command.shop}. "
                f"New balance: {new_qty:g} ({command.shop}). "
                "(Couldn't fetch the combined total just now.)"
            )

        is_low = False
        if total is not None:
            try:
                low_items = store.list_low_stock(threshold)
                is_low = any(item["product"] == product and item["colour"] == colour for item in low_items)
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
                "colour": colour,
                "shop": command.shop,
                "new_qty": new_qty,
                "total": total,
                "low_stock": is_low,
            },
        )

    return Result(False, _UNPARSEABLE_MSG)
