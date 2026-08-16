"""Plain text -> structured Command.

No Flask/HTTP dependency here (per spec Boundaries) - this module only knows
how to turn a chat message into a `Command`. `ledger.py` is the one that
knows what a command *means* against the catalog/stock. Keeping this split
means a future WhatsApp webhook can reuse both modules untouched and only
`app.py` changes.

The shop token in "sell"/"add" messages is matched against the real shop
codes in `ledger.SHOPS` (e.g. "R1-KELTRON", "R2-ALAM", "R3") rather than a
fixed regex character class - unlike the old "Shop A"/"Shop B" demo catalog,
the real shop codes don't share a simple single-letter-suffix pattern, so the
regex is built directly from the known shop list.
"""

import re
from dataclasses import dataclass
from typing import Optional

from ledger import SHOPS

EXAMPLE_HELP = (
    'Sorry, I didn\'t understand that. Try:\n'
    '  "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"\n'
    '  "add 20m Royal Blue Phoenix 0.8, R2-ALAM"\n'
    '  "stock Royal Blue Phoenix 0.8"'
)

# Longest-first so an alternation match can't stop early on a shorter shop
# code that happens to be a prefix of a longer one.
_SHOP_LOOKUP = {shop.lower(): shop for shop in SHOPS}
_SHOP_PATTERN = "|".join(re.escape(shop) for shop in sorted(SHOPS, key=len, reverse=True))

_QTY = r"(?P<qty>\d+(?:\.\d+)?)\s*m?\.?"
_ITEM = r"(?P<item>.+?)"
_SHOP = rf"(?P<shop>{_SHOP_PATTERN})"

SELL_RE = re.compile(rf"^\s*sell\s+{_QTY}\s+{_ITEM}\s*,?\s*{_SHOP}\s*$", re.IGNORECASE)
ADD_RE = re.compile(rf"^\s*(?:add|restock)\s+{_QTY}\s+{_ITEM}\s*,?\s*{_SHOP}\s*$", re.IGNORECASE)

# Fallback for an old/unrecognized shop code (e.g. the retired "Shop A"):
# the strict regexes above only match a *known* shop code, so a sell/add
# message naming some other shop would otherwise fall all the way through
# to a generic "didn't understand that" reply. These loose variants require
# an explicit comma before the shop (the only reliable boundary once the
# trailing text is no longer a known, comma-free token) and accept *any*
# non-empty trailing text as the (invalid) shop, so ledger.apply_command's
# existing "please specify a valid shop" check - which already lists
# ledger.SHOPS - is the one that reports it, per the I/O matrix ("Old/invalid
# shop code -> Rejected, valid shop list shown").
_SHOP_ANY = r"(?P<shop>[^,]+?)"

SELL_RE_LOOSE = re.compile(rf"^\s*sell\s+{_QTY}\s+{_ITEM}\s*,\s*{_SHOP_ANY}\s*$", re.IGNORECASE)
ADD_RE_LOOSE = re.compile(rf"^\s*(?:add|restock)\s+{_QTY}\s+{_ITEM}\s*,\s*{_SHOP_ANY}\s*$", re.IGNORECASE)

QUERY_RE = re.compile(r"^\s*(?:stock|query|check)\s+(?P<item>.+?)\s*$", re.IGNORECASE)


@dataclass
class Command:
    """Structured result of parsing a chat message.

    type: "sell" | "add" | "query" | "unknown"
    item_text: raw item description, e.g. "Royal Blue Phoenix 0.8" (catalog
        lookup happens in ledger.py, not here)
    shop: normalized shop code (e.g. "R1-KELTRON") for sell/add; None for query
    quantity: parsed number for sell/add; None for query
    error: human-readable help text, set only when type == "unknown"
    """

    type: str
    item_text: Optional[str] = None
    shop: Optional[str] = None
    quantity: Optional[float] = None
    raw_text: str = ""
    error: Optional[str] = None


def _normalize_shop(raw_shop: str) -> str:
    return _SHOP_LOOKUP.get(raw_shop.strip().lower(), raw_shop.strip())


def parse_message(text: str) -> Command:
    """Parse a free-text chat message into a Command. Never raises - an
    unrecognized message becomes type="unknown" with example-format help text,
    so a bad message is always surfaced to staff rather than silently dropped
    or misapplied."""
    raw = text if text is not None else ""
    stripped = raw.strip()
    if not stripped:
        return Command(type="unknown", raw_text=raw, error=EXAMPLE_HELP)

    match = SELL_RE.match(stripped) or SELL_RE_LOOSE.match(stripped)
    if match:
        return Command(
            type="sell",
            item_text=match.group("item").strip(),
            shop=_normalize_shop(match.group("shop")),
            quantity=float(match.group("qty")),
            raw_text=raw,
        )

    match = ADD_RE.match(stripped) or ADD_RE_LOOSE.match(stripped)
    if match:
        return Command(
            type="add",
            item_text=match.group("item").strip(),
            shop=_normalize_shop(match.group("shop")),
            quantity=float(match.group("qty")),
            raw_text=raw,
        )

    match = QUERY_RE.match(stripped)
    if match:
        return Command(type="query", item_text=match.group("item").strip(), raw_text=raw)

    return Command(type="unknown", raw_text=raw, error=EXAMPLE_HELP)
