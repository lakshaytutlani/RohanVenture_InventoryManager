"""Flask entrypoint: serves the chat UI and routes messages through
parser.py + ledger.py.

This file is intentionally thin - all the actual command parsing and stock
rules live in parser.py / ledger.py, which know nothing about Flask or HTTP.
That split is what lets a future real WhatsApp webhook replace this file
without touching the logic underneath (see README.md / spec Design Notes).
"""

import os

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

import ledger
import parser as msg_parser
from sheets_client import GoogleSheetsStore, InMemoryStore

load_dotenv()

app = Flask(__name__)

try:
    LOW_STOCK_THRESHOLD = int(
        os.environ.get("LOW_STOCK_THRESHOLD", ledger.DEFAULT_LOW_STOCK_THRESHOLD)
    )
except ValueError:
    app.logger.warning(
        "LOW_STOCK_THRESHOLD env var is not a valid number - falling back to "
        "the default (%s).",
        ledger.DEFAULT_LOW_STOCK_THRESHOLD,
    )
    LOW_STOCK_THRESHOLD = ledger.DEFAULT_LOW_STOCK_THRESHOLD


def _build_store():
    """Use the real Google Sheet if credentials are configured, otherwise fall
    back to a seeded in-memory store so the pilot can still be clicked through
    locally without setup. Real deployments should always set both env vars -
    see README.md."""
    sheet_id = os.environ.get("GOOGLE_SHEET_ID")
    credentials_path = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON_PATH")
    if sheet_id and credentials_path:
        try:
            return GoogleSheetsStore(sheet_id=sheet_id, credentials_path=credentials_path)
        except Exception as exc:
            raise SystemExit(
                "Could not connect to the Google Sheet with the configured "
                "GOOGLE_SHEET_ID / GOOGLE_SERVICE_ACCOUNT_JSON_PATH "
                f"({exc}). Double-check the setup steps in README.md - "
                "section 1 (service account + Sheet sharing) and section 2 "
                "(.env values) are the usual culprits."
            ) from exc

    app.logger.warning(
        "GOOGLE_SHEET_ID / GOOGLE_SERVICE_ACCOUNT_JSON_PATH not set - using an "
        "in-memory store for this run. Data will NOT persist. See README.md to "
        "connect a real Google Sheet."
    )
    from seed_catalog import seed

    store = InMemoryStore()
    seed(store)
    return store


store = _build_store()


@app.route("/")
def index():
    return render_template("chat.html")


@app.route("/message", methods=["POST"])
def message():
    payload = request.get_json(silent=True) or request.form
    text = ""
    if payload:
        raw_text = payload.get("text") if hasattr(payload, "get") else None
        if isinstance(raw_text, str):
            text = raw_text.strip()
    try:
        command = msg_parser.parse_message(text)
        result = ledger.apply_command(command, store, threshold=LOW_STOCK_THRESHOLD)
    except Exception:
        app.logger.exception("Unexpected error handling /message")
        return jsonify(
            {
                "reply": "Sorry, something went wrong on our end. Please try again.",
                "ok": False,
            }
        ), 200
    return jsonify({"reply": result.message, "ok": result.ok})


if __name__ == "__main__":
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug, port=5000)
