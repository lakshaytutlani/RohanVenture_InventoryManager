"""Plain text -> structured Command.

No Flask/HTTP and no Sheets dependency here (per spec Boundaries) - this module
only knows how to turn a chat message into a `Command`. `ledger.py` is the one
that knows what a command *means* against the catalog/stock. Keeping this split
means a future WhatsApp webhook can reuse both modules untouched and only
`app.py` changes.
"""

import re
from dataclasses import dataclass
from typing import Optional

EXAMPLE_HELP = (
    'Sorry, I didn\'t understand that. Try:\n'
    '  "sell 5m navy velvet, Shop A"\n'
    '  "add 20m navy velvet, Shop B"\n'
    '  "stock navy velvet"'
)

_QTY = r"(?P<qty>\d+(?:\.\d+)?)\s*m?\.?"
_ITEM = r"(?P<item>.+?)"
_SHOP = r"(?P<shop>shop\s*[ab])"

SELL_RE = re.compile(rf"^\s*sell\s+{_QTY}\s+{_ITEM}\s*,?\s*{_SHOP}\s*$", re.IGNORECASE)
ADD_RE = re.compile(rf"^\s*(?:add|restock)\s+{_QTY}\s+{_ITEM}\s*,?\s*{_SHOP}\s*$", re.IGNORECASE)
QUERY_RE = re.compile(r"^\s*(?:stock|query|check)\s+(?P<item>.+?)\s*$", re.IGNORECASE)


@dataclass
class Command:
    """Structured result of parsing a chat message.

    type: "sell" | "add" | "query" | "unknown"
    item_text: raw item description, e.g. "navy velvet" (catalog lookup happens
        in ledger.py, not here)
    shop: normalized "Shop A" / "Shop B" for sell/add; None for query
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
    letter = raw_shop.strip()[-1].upper()
    return f"Shop {letter}"


def parse_message(text: str) -> Command:
    """Parse a free-text chat message into a Command. Never raises - an
    unrecognized message becomes type="unknown" with example-format help text,
    so a bad message is always surfaced to staff rather than silently dropped
    or misapplied."""
    raw = text if text is not None else ""
    stripped = raw.strip()
    if not stripped:
        return Command(type="unknown", raw_text=raw, error=EXAMPLE_HELP)

    match = SELL_RE.match(stripped)
    if match:
        return Command(
            type="sell",
            item_text=match.group("item").strip(),
            shop=_normalize_shop(match.group("shop")),
            quantity=float(match.group("qty")),
            raw_text=raw,
        )

    match = ADD_RE.match(stripped)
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
