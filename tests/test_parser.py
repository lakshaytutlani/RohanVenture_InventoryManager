import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from parser import parse_message


def test_parse_sell_with_comma():
    cmd = parse_message("sell 5m navy velvet, Shop A")
    assert cmd.type == "sell"
    assert cmd.item_text == "navy velvet"
    assert cmd.quantity == 5.0
    assert cmd.shop == "Shop A"


def test_parse_sell_without_comma():
    cmd = parse_message("sell 5m navy velvet Shop A")
    assert cmd.type == "sell"
    assert cmd.item_text == "navy velvet"
    assert cmd.shop == "Shop A"


def test_parse_sell_lowercase_shop():
    cmd = parse_message("sell 5m navy velvet, shop b")
    assert cmd.type == "sell"
    assert cmd.shop == "Shop B"


def test_parse_add():
    cmd = parse_message("add 20m navy velvet, Shop B")
    assert cmd.type == "add"
    assert cmd.item_text == "navy velvet"
    assert cmd.quantity == 20.0
    assert cmd.shop == "Shop B"


def test_parse_add_restock_synonym():
    cmd = parse_message("restock 20m navy velvet, Shop B")
    assert cmd.type == "add"
    assert cmd.quantity == 20.0


def test_parse_query():
    cmd = parse_message("stock navy velvet")
    assert cmd.type == "query"
    assert cmd.item_text == "navy velvet"
    assert cmd.shop is None
    assert cmd.quantity is None


def test_parse_query_synonym():
    cmd = parse_message("check navy velvet")
    assert cmd.type == "query"
    assert cmd.item_text == "navy velvet"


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
    cmd = parse_message("sell 5m navy velvet")
    assert cmd.type == "unknown"


def test_parse_decimal_quantity():
    cmd = parse_message("sell 5.5m navy velvet, Shop A")
    assert cmd.type == "sell"
    assert cmd.quantity == 5.5


def test_parse_preserves_raw_text():
    text = "sell 5m navy velvet, Shop A"
    cmd = parse_message(text)
    assert cmd.raw_text == text
