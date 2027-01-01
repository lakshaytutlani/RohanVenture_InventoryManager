# Rohan Fabrics - Stock Ledger Pilot (Chat Demo)

A dead-simple chat interface for tracking fabric/leatherette stock across
Rohan Fabrics' three real shops, backed by a Google Sheet as the shared
ledger. This is a **pilot / stepping stone** toward a real WhatsApp Business
API integration later - for now, staff use a plain web chat page that
understands the same kind of short text commands.

**What it does:** sell (subtract stock), restock (add stock), live stock
query, and a low-stock "needs reorder" view - all against the real catalog of
8 products (Phoenix 0.8, Mayur E60 0.8, Polynova Sakka, BMD roof, BUS Print,
Matting, Mangolian, Polynova Nappa)
x variant (colour/design, product-specific) x 3 shops (R1-KELTRON, R2-ALAM,
R3). The catalog starts **empty** - there's no fixed pre-seeded list of
products x variants; the owner adds each real (product, variant) item by hand
via the `/catalog` "Add Item" page as it comes up.

**What it deliberately does not do (out of scope for this pilot):** real
WhatsApp integration, or any CRM/follow-up/payment features.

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
for a 3-shop pilot's message volume.

## 2. Configure this project

```bash
cp .env.example .env
```

Edit `.env` and fill in:

- `GOOGLE_SHEET_ID` - the ID you copied in step 5 above.
- `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` - path to the JSON key file from step 4.
- `LOW_STOCK_THRESHOLD` - total (across R1-KELTRON + R2-ALAM + R3) quantity
  below which an item is flagged for reorder. Defaults to `20` if left blank.

## 3. Install dependencies

Use a virtual environment to keep this isolated from other Python projects:

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 4. Catalog bootstrap (one-time, optional)

The catalog is **not** bulk pre-seeded any more - only ~10-15 real items
exist total, so the owner adds each one by hand via the `/catalog` page
once the app is running (see step 6). `seed_catalog.py` is kept only as a
stable, no-op bootstrap hook (it creates a **Stock** tab on the Sheet if one
doesn't exist yet, with zero rows); running it is optional and safe to run
more than once.

```bash
python seed_catalog.py
```

## 5. Run the app

```bash
python app.py
```

Open `http://localhost:5000` in a browser.

## 6. Add real catalog items

Since the catalog starts empty, go to `http://localhost:5000/catalog` and use
the "Add Item" form to add each real (product, variant) pair - pick one of
the 8 fixed product names (Phoenix 0.8, Mayur E60 0.8, Polynova Sakka, BMD
roof, BUS Print, Matting, Mangolian, Polynova Nappa) and type the variant (a
colour for most products, a design name for BUS Print). Each new item starts at 0 stock across all 3 shops.
`/catalog` also lists everything added so far.

## 7. Use the chat

Staff type messages like:

- `sell 5m Royal Blue Phoenix 0.8, R1-KELTRON`
- `add 20m Royal Blue Phoenix 0.8, R2-ALAM`
- `stock Royal Blue Phoenix 0.8`

and the chat replies with the result, while the Google Sheet updates live -
so the owner can also open the Sheet directly at any time to eyeball or
manually correct it. Only items already added via `/catalog` can be sold,
restocked, or queried - an unrecognized item gets a "not in catalog" reply
with close-match suggestions from what's actually in the catalog.

### Running without Google Sheets

If you start `app.py` without setting `GOOGLE_SHEET_ID` /
`GOOGLE_SERVICE_ACCOUNT_JSON_PATH` in `.env`, it automatically falls back to
an in-memory store (starting empty, same as a fresh Sheet) so you can click
through the chat UI locally. **Nothing persists between restarts in this
mode** - it's only useful for a quick look at the UI, not for real use across
the three shops.

## Message format

| You type | What happens |
|---|---|
| `sell <qty>m <variant> <product>, R1-KELTRON` (or `R2-ALAM` / `R3`) | Subtracts `<qty>` from that shop's stock, if enough is available |
| `add <qty>m <variant> <product>, R1-KELTRON` (or any shop, or `restock ...`) | Adds `<qty>` to that shop's stock |
| `stock <variant> <product>` (or `query ...` / `check ...`) | Shows quantity per shop + total |

`<product>` must be one of the 8 fixed product names (e.g. `Phoenix 0.8`,
`Mayur E60 0.8`, `Matting`); `<variant>` is whatever's already been added for that
product via `/catalog` (case-insensitive). The comma before the shop is
optional (`sell 5m Royal Blue Phoenix 0.8 R1-KELTRON` also works), and shop
codes are case-insensitive. The `m` unit suffix on the quantity is also
optional - `sell 5 Royal Blue Phoenix 0.8, R1-KELTRON` works exactly the
same as `sell 5m Royal Blue Phoenix 0.8, R1-KELTRON`.

## Other pages

- `/dashboard` - full stock balance across every catalog item, with
  low-stock rows flagged (read-only; doesn't touch the Reorder tab).
- `/catalog` - lists every (product, variant) item added so far, plus the
  "Add Item" form described in step 6 above.
- `/stock-in` - bulk stock entry via CSV upload (or a JSON body of rows),
  applied row-by-row through the same `ledger.apply_command` rules as the
  chat, with a per-row applied/rejected summary.

## Deployment note: single process only

This pilot's atomicity guarantee ("every stock-changing message applies
atomically, no double-counting") is enforced with an in-process lock around
each store update, not a Sheets-side lock. That means it only holds if the
app runs as a **single process**. Do not run this behind multiple gunicorn/uWSGI
workers, multiple app instances, or any other form of horizontal scaling -
concurrent processes can race on the same Sheet row and double-count a
sale/restock. If you outgrow a single process, this needs a real
distributed lock (or a Sheets-side compare-and-set) before scaling out.

## Deploying to Render

This pilot is designed to run as a single always-on process (see the note
above), which fits Render's free web service tier well. Steps:

1. **Push this repo to GitHub** (if you haven't already).
2. **Create a Render account** at [render.com](https://render.com) (free) and
   connect your GitHub account.
3. **New -> Blueprint**, point it at this repo. Render will read
   `render.yaml` and set up the service automatically (build command, start
   command, single instance, no autoscaling - `--workers 1` is baked into the
   start command on purpose, per the single-process constraint above).
4. **Add the Google Sheet ID**: in the service's Environment tab, set
   `GOOGLE_SHEET_ID` to the value from Setup step 5 above (`render.yaml`
   leaves this one blank on purpose - it's specific to your Sheet).
5. **Upload the service account key as a Secret File**: in the service's
   Environment tab, under **Secret Files**, add a file at path
   `/etc/secrets/service-account.json` and paste the contents of the JSON key
   from Setup step 4. `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` is already set to
   that same path in `render.yaml`, so no extra config needed once the file
   is uploaded. **Never commit the JSON key itself to git** - only paste its
   contents into Render's Secret Files UI.
6. **Deploy**. Render auto-deploys on every push to your repo's main branch
   from here on.

Once live, share the Render URL with your accountant/staff instead of
`localhost` - everything else (chat, dashboard, catalog, bulk stock-in,
analytics) works the same.

## Running the tests

`parser.py` and `ledger.py` have zero Flask/HTTP or live-Sheets dependency,
so their tests run instantly, offline, with no Google credentials:

```bash
pytest tests/
```

## Project layout

- `app.py` - Flask entrypoint; serves the chat UI, `/dashboard`, `/catalog`,
  and `/stock-in`, and routes messages to parser/ledger.
- `parser.py` - turns plain chat text into a structured `Command`
  (sell/add/query/unknown). No Sheets or Flask dependency. Shop codes are
  matched against the real `ledger.SHOPS` list (R1-KELTRON, R2-ALAM, R3).
- `ledger.py` - the business rules: catalog membership, sufficient-stock
  checks, atomic stock updates, low-stock flagging. No Sheets or Flask
  dependency either - it operates against any `StockStore`. Holds the fixed
  5-product list (`PRODUCTS`) and 3-shop list (`SHOPS`); catalog *membership*
  (which product/variant pairs actually exist) is read live from the store,
  never hardcoded.
- `sheets_client.py` - the only file that imports `gspread`. Defines the
  `StockStore` interface plus two implementations: `GoogleSheetsStore` (the
  real Sheet) and `InMemoryStore` (used by tests / local dev without
  credentials). Includes `seed_item()` for adding a new catalog item at 0
  stock.
- `seed_catalog.py` - no-op bootstrap hook; the catalog starts empty, so
  there's nothing to bulk-seed (kept for a stable entrypoint / interface
  stability).
- `bulk_entry.py` - CSV/JSON row parsing and batch-apply logic behind
  `/stock-in`. No Flask dependency; reuses `ledger.apply_command` per row.
- `templates/chat.html` - the minimal chat UI.
- `templates/dashboard.html` - the read-only stock table (`/dashboard`).
- `templates/catalog.html` - the catalog list + "Add Item" form (`/catalog`).
- `templates/stock_in.html` - the bulk CSV upload page (`/stock-in`).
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

## Car Studio

`/studio` (public) lets visitors try seat designs and colours in a car cabin. The
last look is saved in the visitor's own browser; nothing is sent to the server.

- `static/studio/studio.js`: cars, colours, designs and ready themes. Add one line to add a car.
- The fabrics come from `catalogues/photos/`. Rebuilding the catalogues also updates the list
  (`shades.json`) and the pictures laid on the seats, roof and mats (`static/catalogues/web/tiles/`).
  Ready themes name fabrics as "range/code", so update `PRESETS` in `studio.js` if one is renamed.
- `static/studio/cabin.js`: puts the fabric on the cabin photo. Used for cars without a 3D
  cabin, and as the fallback where a phone cannot draw 3D.
- `static/studio/cabin3d.js`, `creta.glb`, `grain.webp`: a 3D cabin for the Creta, switched off for
  now (`MODELS_3D` in `studio.js`). The first two
  are built from `studio/3d/` with `npm install && npm run build` (about 2 minutes). `model.mjs` is the
  shape, `build.mjs` works out the daylight, `viewer.mjs` is the drawing. The leather grain comes from
  the Turkish Leather Tan photo. It is a Creta-size cabin, not an exact copy. An artist's `.glb` can
  replace it if its materials use the same names.
- `studio/build.py`: turns the photos in `studio/photos/` into the layers in
  `static/studio/cabins/`. The cabin photos are AI-made and show a typical cabin, not exact models.

## PDF catalogues

The public page (`/`) offers the PDFs in `static/catalogues/` for download, and
`/view/<slug>` shows the same pages as images, for reading on a phone. Both are
built from the photos in `catalogues/photos/`, where each file name sets the
photo's order and label. To change them, follow
`catalogues/HOW TO UPDATE.md`: edit the photos, double-click
`catalogues/Update catalogues.command`, check the PDFs, then push.

The build also makes the pictures and the shade finder on the public page
(`catalogues/website.py`, saved in `static/catalogues/web/`), so new photos show up
there too.

The build needs Google Chrome, `pymupdf` and `pillow` on your own computer; the
server needs none of them. These files are separate from the stock catalog on
the `/catalog` page.
