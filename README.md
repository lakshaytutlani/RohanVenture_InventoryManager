# Rohan Fabrics - Stock Ledger Pilot (Chat Demo)

A dead-simple chat interface for tracking fabric/leatherette stock across
Rohan Fabrics' two Karol Bagh shops, backed by a Google Sheet as the shared
ledger. This is a **pilot / stepping stone** toward a real WhatsApp Business
API integration later - for now, staff use a plain web chat page that
understands the same kind of short text commands.

**What it does:** sell (subtract stock), restock (add stock), live stock
query, and a low-stock "needs reorder" view - all against a fixed catalog of
10 fabric types x 15 colours x 2 shops.

**What it deliberately does not do (out of scope for this pilot):** real
WhatsApp integration, editing the catalog via chat, or any CRM/follow-up/
payment features.

---

## 1. Setup a Google Sheet + service account (one-time, ~10 minutes)

You need this to run against the real, shared Sheet. (You can also try the
app without doing any of this - see "Running without Google Sheets" below.)

1. **Create a Google Cloud project** (free): go to
   [console.cloud.google.com](https://console.cloud.google.com), create a new
   project (e.g. "rohan-fabrics-pilot").
2. **Enable the Google Sheets API** for that project: in the console, search
   for "Google Sheets API" and click **Enable**.
3. **Create a service account**: APIs & Services -> Credentials -> Create
   Credentials -> Service account. Give it any name (e.g.
   `rohan-fabrics-bot`). You don't need to grant it any project-level roles.
4. **Create a JSON key** for that service account: open the service account
   -> Keys tab -> Add Key -> Create new key -> JSON. This downloads a `.json`
   file - save it somewhere on your machine (e.g. `service-account.json` in
   this project folder). **Do not commit this file to git.**
5. **Create the Google Sheet**: go to [sheets.google.com](https://sheets.google.com)
   and create a new, blank spreadsheet (e.g. "Rohan Fabrics Stock Ledger").
   Copy its ID from the URL:
   `https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit`
6. **Share the Sheet with the service account**: open the service account's
   details in Google Cloud Console and copy its email address (looks like
   `rohan-fabrics-bot@your-project.iam.gserviceaccount.com`). In the Google
   Sheet, click **Share** and give that email address **Editor** access.

That's it - no paid tier needed, this all stays within Google's free quotas
for a 2-shop pilot's message volume.

## 2. Configure this project

```bash
cp .env.example .env
```

Edit `.env` and fill in:

- `GOOGLE_SHEET_ID` - the ID you copied in step 5 above.
- `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` - path to the JSON key file from step 4.
- `LOW_STOCK_THRESHOLD` - total (Shop A + Shop B) quantity below which an item
  is flagged for reorder. Defaults to `20` if left blank.

## 3. Install dependencies

Use a virtual environment to keep this isolated from other Python projects:

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 4. Seed the catalog (one-time)

This populates the Sheet with the fixed 10-product x 15-colour catalog for
both shops, all starting at 0 stock. It's safe to run more than once - it
skips rows that already exist.

```bash
python seed_catalog.py
```

You should see a new **Stock** tab appear in the Sheet with 150 rows
(10 x 15), plus an empty **Reorder** tab that fills in automatically once
items drop below the low-stock threshold.

## 5. Run the app

```bash
python app.py
```

Open `http://localhost:5000` in a browser. Staff type messages like:

- `sell 5m navy velvet, Shop A`
- `add 20m navy velvet, Shop B`
- `stock navy velvet`

and the chat replies with the result, while the Google Sheet updates live -
so the owner can also open the Sheet directly at any time to eyeball or
manually correct it.

### Running without Google Sheets

If you start `app.py` without setting `GOOGLE_SHEET_ID` /
`GOOGLE_SERVICE_ACCOUNT_JSON_PATH` in `.env`, it automatically falls back to
an in-memory store (seeded the same way) so you can click through the chat
UI locally. **Nothing persists between restarts in this mode** - it's only
useful for a quick look at the UI, not for real use across the two shops.

## Message format

| You type | What happens |
|---|---|
| `sell <qty>m <colour> <product>, Shop A` (or `Shop B`) | Subtracts `<qty>` from that shop's stock, if enough is available |
| `add <qty>m <colour> <product>, Shop A` (or `Shop B`, or `restock ...`) | Adds `<qty>` to that shop's stock |
| `stock <colour> <product>` (or `query ...` / `check ...`) | Shows quantity per shop + total |

The comma before the shop is optional (`sell 5m navy velvet Shop A` also
works), and shop names are case-insensitive. The `m` unit suffix on the
quantity is also optional - `sell 5 navy velvet, Shop A` works exactly the
same as `sell 5m navy velvet, Shop A`.

## Deployment note: single process only

This pilot's atomicity guarantee ("every stock-changing message applies
atomically, no double-counting") is enforced with an in-process lock around
each store update, not a Sheets-side lock. That means it only holds if the
app runs as a **single process**. Do not run this behind multiple gunicorn/uWSGI
workers, multiple app instances, or any other form of horizontal scaling -
concurrent processes can race on the same Sheet row and double-count a
sale/restock. If you outgrow a single process, this needs a real
distributed lock (or a Sheets-side compare-and-set) before scaling out.

## Running the tests

`parser.py` and `ledger.py` have zero Flask/HTTP or live-Sheets dependency,
so their tests run instantly, offline, with no Google credentials:

```bash
pytest tests/
```

## Project layout

- `app.py` - Flask entrypoint; serves the chat UI, routes messages to
  parser/ledger.
- `parser.py` - turns plain chat text into a structured `Command`
  (sell/add/query/unknown). No Sheets or Flask dependency.
- `ledger.py` - the business rules: catalog membership, sufficient-stock
  checks, atomic stock updates, low-stock flagging. No Sheets or Flask
  dependency either - it operates against any `StockStore`.
- `sheets_client.py` - the only file that imports `gspread`. Defines the
  `StockStore` interface plus two implementations: `GoogleSheetsStore` (the
  real Sheet) and `InMemoryStore` (used by tests / local dev without
  credentials).
- `seed_catalog.py` - one-time, idempotent catalog seed script.
- `templates/chat.html` - the minimal chat UI.
- `tests/` - `test_parser.py` and `test_ledger.py`, both run fully offline
  against `InMemoryStore`.

## Why this design

Message parsing (`parser.py`) and stock rules (`ledger.py`) are kept
completely separate from the Flask transport (`app.py`) and from the Sheets
client (`sheets_client.py`). That means swapping this demo chat UI for a real
WhatsApp Business API webhook later only requires a new thin entrypoint next
to `app.py` - the parsing and business logic don't change. Google Sheets was
chosen over a database because it's free, and because the shop owner wants to
be able to open and eyeball (or manually correct) the ledger directly at any
time.
