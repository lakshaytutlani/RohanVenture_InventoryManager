import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from parser import parse_message


def test_parse_sell_with_comma():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R1-KELTRON")
    assert cmd.type == "sell"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.quantity == 5.0
    assert cmd.shop == "R1-KELTRON"


def test_parse_sell_without_comma():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8 R1-KELTRON")
    assert cmd.type == "sell"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.shop == "R1-KELTRON"


def test_parse_sell_lowercase_shop():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, r2-alam")
    assert cmd.type == "sell"
    assert cmd.shop == "R2-ALAM"


def test_parse_sell_shop_r3():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, R3")
    assert cmd.type == "sell"
    assert cmd.shop == "R3"


def test_parse_add():
    cmd = parse_message("add 20m Royal Blue Phoenix 0.8, R2-ALAM")
    assert cmd.type == "add"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.quantity == 20.0
    assert cmd.shop == "R2-ALAM"


def test_parse_add_restock_synonym():
    cmd = parse_message("restock 20m Royal Blue Phoenix 0.8, R2-ALAM")
    assert cmd.type == "add"
    assert cmd.quantity == 20.0


def test_parse_query():
    cmd = parse_message("stock Royal Blue Phoenix 0.8")
    assert cmd.type == "query"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.shop is None
    assert cmd.quantity is None


def test_parse_query_synonym():
    cmd = parse_message("check Royal Blue Phoenix 0.8")
    assert cmd.type == "query"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"


def test_parse_unrecognized_message_gives_help():
    cmd = parse_message("asdkj sell something")
    assert cmd.type == "unknown"
    assert cmd.error
    assert "sell 5m" in cmd.error


def test_parse_empty_message():
    cmd = parse_message("")
    assert cmd.type == "unknown"
    assert cmd.error


def test_parse_sell_missing_shop_is_unrecognized():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8")
    assert cmd.type == "unknown"


def test_parse_decimal_quantity():
    cmd = parse_message("sell 5.5m Royal Blue Phoenix 0.8, R1-KELTRON")
    assert cmd.type == "sell"
    assert cmd.quantity == 5.5


def test_parse_preserves_raw_text():
    text = "sell 5m Royal Blue Phoenix 0.8, R1-KELTRON"
    cmd = parse_message(text)
    assert cmd.raw_text == text


def test_parse_multiword_product_name():
    cmd = parse_message("sell 5m Design 12 Mayur E60 0.8, R3")
    assert cmd.type == "sell"
    assert cmd.item_text == "Design 12 Mayur E60 0.8"
    assert cmd.shop == "R3"


# ---------------------------------------------------------------------------
# Old / unrecognized shop codes - still parsed as sell/add (with the raw shop
# text preserved) so ledger.apply_command can reject with a valid-shop-list
# message, rather than falling through to a generic "didn't understand" reply.
# ---------------------------------------------------------------------------


def test_parse_sell_old_shop_code_with_comma_still_parses_as_sell():
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8, Shop A")
    assert cmd.type == "sell"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.shop == "Shop A"
    assert cmd.quantity == 5.0


def test_parse_add_old_shop_code_with_comma_still_parses_as_add():
    cmd = parse_message("add 5m Royal Blue Phoenix 0.8, Shop B")
    assert cmd.type == "add"
    assert cmd.item_text == "Royal Blue Phoenix 0.8"
    assert cmd.shop == "Shop B"


def test_parse_sell_unrecognized_shop_without_comma_is_unrecognized():
    # No reliable item/shop boundary without a known shop token or a comma.
    cmd = parse_message("sell 5m Royal Blue Phoenix 0.8 Shop A")
    assert cmd.type == "unknown"
