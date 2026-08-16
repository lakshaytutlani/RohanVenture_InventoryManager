"""Bulk stock-in: apply a batch of invoice rows (product, variant, quantity,
shop) against the shared stock store.

Transport-agnostic on purpose (same rule as ledger.py/parser.py per the spec's
Boundaries) - this module never imports Flask. It builds `parser.Command`
objects directly from structured rows (form fields or parsed CSV rows) rather
than round-tripping through `parser.parse_message` text parsing, since the
form/CSV already provides structured fields (see spec Design Notes). Every
row is funneled through `ledger.apply_command` for all validation/atomicity,
so no stock-mutation logic is duplicated here.

Each row is validated and applied independently - one bad row never blocks or
rolls back a valid row (per spec Boundaries: "Each batch row is validated and
applied independently").
"""

import csv
import io
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ledger import SHOPS, apply_command
from parser import Command

EXPECTED_HEADERS = ["product", "variant", "quantity", "shop"]
# Optional trailing "remarks" column - CSVs without it still validate fine
# (see _normalize_csv_headers below); CSVs that do include it get remarks
# passed through as the movement log comment.
EXPECTED_HEADERS_WITH_REMARKS = EXPECTED_HEADERS + ["remarks"]

# Recognized row fields - anything else a client sends (JSON rows aren't
# schema-validated) is stripped out before a row is ever echoed back, so
# arbitrary extra client-supplied keys aren't reflected unbounded. "remarks"
# is included because it's a recognized, validated field per the movement
# log feature (passed through to apply_command as `comment`), not arbitrary
# client input.
ROW_FIELDS = ("product", "variant", "quantity", "shop", "remarks")

# Upper bound on CSV data rows accepted in a single upload. Guards against an
# accidentally-huge file (or a hostile one) being read fully into memory and
# processed row by row before the caller sees any feedback.
MAX_ROWS = 1000


@dataclass
class RowResult:
    """Outcome of applying a single bulk stock-in row: whether it succeeded,
    the human-readable message (reused from ledger.Result), a snapshot of the
    row limited to recognized fields (for echoing back in a per-row summary -
    never the raw input dict), and its position in the batch (1-indexed, for
    user-facing "row N" messages)."""

    ok: bool
    message: str
    row: Dict
    index: int


def _clean_row(row: Dict) -> Dict:
    """Restrict a row to the recognized product/variant/quantity/shop fields
    before it's echoed back in a RowResult, so extra client-supplied keys
    (only possible via the unvalidated JSON `rows` path) are never reflected
    back unbounded."""
    return {field: row.get(field) for field in ROW_FIELDS}


def _normalize_shop(raw_shop) -> str:
    """Trim whitespace and normalize casing so "r1-keltron", "R1-KELTRON",
    " R1-Keltron " all resolve to the canonical shop code from ledger.SHOPS.
    Anything that doesn't case-insensitively match a known shop is returned
    trimmed but otherwise unchanged, so ledger.apply_command's own "valid
    shop" error message still shows the (trimmed) value the submitter typed."""
    trimmed = str(raw_shop or "").strip()
    for shop in SHOPS:
        if trimmed.lower() == shop.lower():
            return shop
    return trimmed


def _coerce_quantity(raw) -> Tuple[Optional[float], Optional[str]]:
    """Parse a raw quantity value into a positive, finite float. Returns
    (quantity, error) - exactly one of which is None. Accepts thousands
    separators (e.g. "1,000") and rejects non-finite values (nan/inf/-inf),
    which would otherwise slip past a plain `<= 0` check and corrupt stock
    via store.update_stock."""
    if raw is None:
        return None, "Quantity is required."
    if isinstance(raw, (int, float)):
        value = float(raw)
    else:
        text = str(raw).strip().replace(",", "")
        if not text:
            return None, "Quantity is required."
        try:
            value = float(text)
        except ValueError:
            return None, f'Quantity "{raw}" is not a number.'
    if not math.isfinite(value):
        return None, "Quantity must be a finite positive number."
    if value <= 0:
        return None, "Quantity must be a positive number."
    return value, None


def apply_batch(rows: List[Dict], store, threshold: float) -> List[RowResult]:
    """Apply a batch of stock-in rows against `store`. Each row is expected to
    have "product", "variant", "quantity", "shop" keys (string values, e.g.
    straight from a form or parsed CSV). Never stops on a failing row -
    collects and returns a RowResult per row so the caller can show a per-row
    applied/rejected summary."""
    results: List[RowResult] = []
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            # The JSON `rows` path isn't schema-validated, so a client can
            # send a non-object entry (e.g. a bare string or number). Reject
            # just this row rather than raising, which would abort the loop
            # and mask stock changes already applied to earlier valid rows.
            results.append(
                RowResult(
                    False,
                    "Row must be an object with product/variant/quantity/shop fields.",
                    {},
                    i,
                )
            )
            continue

        clean_row = _clean_row(row)

        product = str(row.get("product") or "").strip()
        variant = str(row.get("variant") or "").strip()
        shop = _normalize_shop(row.get("shop"))

        if not product or not variant:
            results.append(
                RowResult(False, "Product and variant are required.", clean_row, i)
            )
            continue

        quantity, qty_error = _coerce_quantity(row.get("quantity"))
        if qty_error:
            results.append(RowResult(False, qty_error, clean_row, i))
            continue

        remarks = str(row.get("remarks") or "").strip()

        item_text = f"{product} {variant}"
        command = Command(type="add", item_text=item_text, shop=shop, quantity=quantity)
        result = apply_command(command, store, threshold=threshold, comment=remarks)
        results.append(RowResult(result.ok, result.message, clean_row, i))

    return results


def parse_csv(file_storage) -> Tuple[Optional[List[Dict]], Optional[str]]:
    """Parse an uploaded CSV file (a Werkzeug FileStorage, or any object with
    a `.read()` returning bytes/str) expecting `product,variant,quantity,shop`
    headers. Returns (rows, error) - exactly one of which is None/empty. On
    any malformed input (missing/wrong headers, empty file, unreadable
    format, too many rows) returns (None, error) - never a partial row list,
    so a bad file can never result in a partial apply."""
    try:
        raw = file_storage.read()
    except Exception as exc:
        return None, f"Could not read the uploaded file: {exc}"

    if isinstance(raw, bytes):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None, "Could not read the uploaded file: not valid UTF-8 text."
    else:
        text = raw

    if not text or not text.strip():
        return None, "The uploaded CSV file is empty."

    try:
        reader = csv.DictReader(io.StringIO(text))
    except Exception as exc:
        return None, f"Could not parse the uploaded file as CSV: {exc}"

    fieldnames = reader.fieldnames
    if not fieldnames:
        return None, "The uploaded CSV file is empty."

    normalized = [f.strip().lower() for f in fieldnames]
    has_remarks = normalized == EXPECTED_HEADERS_WITH_REMARKS
    if normalized != EXPECTED_HEADERS and not has_remarks:
        return None, (
            "The CSV header must be exactly "
            f"\"{','.join(EXPECTED_HEADERS)}\" "
            f"(optionally with a trailing \"remarks\" column) - got \"{','.join(fieldnames)}\"."
        )

    rows: List[Dict] = []
    for raw_row in reader:
        if len(rows) >= MAX_ROWS:
            return None, (
                f"The uploaded CSV file has too many rows (max {MAX_ROWS}). "
                "Split it into smaller batches and try again."
            )
        row = {
            "product": (raw_row.get("product") or "").strip(),
            "variant": (raw_row.get("variant") or "").strip(),
            "quantity": (raw_row.get("quantity") or "").strip(),
            "shop": (raw_row.get("shop") or "").strip(),
        }
        # Only include "remarks" when the header actually has that column,
        # so a plain 4-column CSV's parsed rows keep their exact original
        # shape (no extra key) - apply_batch treats a missing key the same
        # as an empty one either way.
        if has_remarks:
            row["remarks"] = (raw_row.get("remarks") or "").strip()
        rows.append(row)

    if not rows:
        return None, "The uploaded CSV file has no data rows."

    return rows, None
