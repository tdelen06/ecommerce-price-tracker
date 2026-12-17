# E-Commerce Intelligence & Price Tracker

**Price Atlas** is a local retail analytics demo built with Python, Beautiful Soup, SQLite and FastAPI. It answers a buying question that a simple price sort gets wrong. Which seller offers the lowest price **among sellers with stock**?

**Synthetic data only.** Both storefronts run locally. No live e-commerce sites are scraped.

**30 pytest checks passed** · Chrome dashboard and download checks passed · Docker build and HTTP replay verified

[Quick start](#quick-start) · [Architecture](#how-data-moves) · [API examples](#rest-api) · [Verification](#verification) · [Türkçe mülakat rehberi](INTERVIEW_GUIDE_TR.md)

![Price Atlas dashboard with an interactive price chart and seller comparison](screenshots/overview.png)

## A two-minute walkthrough

1. Open **Arc Studio Headphones**. Northline fell from $155 to $145. Bluepeak is $166. Cedar lists $160 but has no stock. The available price gap is $21.
2. Switch from 14 to 7 days. Hover over a point to inspect its date and listed price. Click a watchlist row to change the chart and seller panel.
3. Search for **PX-103**. All three sellers have zero units. The best price is missing, never zero. Filtering the table leaves the chart on the last selected product until you choose a row.
4. Open **Collection log → Issues only**. The JSON source deliberately repeats one offer and submits a negative price on May 14. Check the skipped and rejected counts.
5. Download the current 24 seller offers as CSV or Excel. Exports cover the full snapshot regardless of table filters.

## Quick start

Use Python 3.13. From the extracted project directory, create an isolated environment.

```sh
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` on Windows PowerShell or `source .venv/bin/activate` on macOS/Linux. Then run:

```sh
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open [the dashboard](http://127.0.0.1:8765/) or [Swagger UI](http://127.0.0.1:8765/docs). The first launch seeds a new database. Stop with Ctrl+C. The dashboard uses local assets. Swagger UI's default JavaScript and CSS require access to its CDN. The [OpenAPI document](http://127.0.0.1:8765/openapi.json) works offline.

### Docker

Use this option with port 8765 free.

```sh
docker build -t price-atlas .
docker run --rm --name price-atlas -p 127.0.0.1:8765:8765 price-atlas
```

The image runs as a non-root user. Container data is temporary. Add `-v atlas-data:/srv/data` before the image name for persistence. No accounts, credentials, paid services or external retail websites are needed.

## How data moves

```mermaid
flowchart LR
    HTML[Store HTML] --> Parse[Beautiful Soup]
    JSON[Marketplace JSON] --> Decode[JSON decoder]
    Parse --> Check[Validate and normalize]
    Decode --> Check
    Check --> DB[(SQLite)]
    Check --> Log[Rejected and skipped counts]
    Log --> DB
    DB --> SQL[Window functions and aggregates]
    SQL --> API[FastAPI]
    SQL --> Reports[CSV and XLSX]
    API --> UI[Dashboard]
    Reports --> UI
```

- [sources.py](sources.py) generates two independent feed formats for eight fictional products and three sellers. The store uses HTML cards. The marketplace serves JSON. The bootstrap uses HTTPX in-process ASGI transport. The optional HTTP mode makes real requests to the two loopback routes.
- [pipeline.py](pipeline.py) checks identifiers, date, metadata, quantity and price. Decimal inputs become integer cents. Invalid rows are counted and the last error per source batch is recorded without saving the raw payload.
- [schema.sql](schema.sql) stores separate product, seller, price, stock and event records. A composite key identifies one SKU, seller and day. Identical observations are skipped. Conflicting repeats are rejected. Both history writes share a transaction.
- SQL `LAG` compares each seller with its previous observed day, including gaps. The **price drops** count includes all listed offers, even unavailable ones. The best price and price gap use only available offers. Stock Δ is the signed change in units.
- [app.py](app.py) exposes read-only queries and report downloads. [The dashboard](static/dashboard.js) uses native browser APIs and SVG.

## Collection and scheduling

In a second activated terminal, try these commands individually:

```sh
python pipeline.py
python pipeline.py --http
python pipeline.py --http --interval 60
```

The first two replay May 1–14, 2030. The second requires the local web server. The scheduler immediately collects the next **simulated** day and repeats 60 seconds after each batch until Ctrl+C. Use `--interval 60` alone to run in-process. Reload the dashboard after each batch. Under Docker, run `docker exec price-atlas python pipeline.py --http --interval 60`.

Transport failures, HTTP 429 and 5xx responses receive up to three attempts with 100 ms and 200 ms backoff. HTTP mode uses a four-second timeout per network operation. Local ASGI calls bypass network timing. If one feed fails, the healthy source still commits. The newest day can therefore be partial. Check the log before comparing coverage. Use one collector at a time. Start with a new `TRACKER_DATA` directory to reproduce the original sample without deleting old runs.

![Collection log with a rejected price and a duplicate](screenshots/log.png)

## REST API

| GET route | Result |
| --- | --- |
| [/api/products](http://127.0.0.1:8765/api/products) | Latest totals by SKU, best available price in cents |
| [/api/products/PX-101/history](http://127.0.0.1:8765/api/products/PX-101/history) | Daily prices, units and changes |
| [/api/products/PX-101/stock](http://127.0.0.1:8765/api/products/PX-101/stock) | Current units and change by seller |
| [/api/products/PX-101/comparison](http://127.0.0.1:8765/api/products/PX-101/comparison) | In-stock offers first, then price |
| [/api/events?limit=50](http://127.0.0.1:8765/api/events?limit=50) | Collection timestamps in UTC and source outcomes |
| [/reports/csv](http://127.0.0.1:8765/reports/csv) · [/reports/xlsx](http://127.0.0.1:8765/reports/xlsx) | Snapshot exports in USD |
| [/feeds/store?day=13](http://127.0.0.1:8765/feeds/store?day=13) · [/feeds/market?day=13](http://127.0.0.1:8765/feeds/market?day=13) | Local HTML and JSON fixtures |

### Example request and response

With the local server running, compare all offers for the headphones.

```sh
curl http://127.0.0.1:8765/api/products/PX-101/comparison
```

The first record in the response array on the last seeded day represents Northline. The price fell by $10 and inventory increased by three units.

```json
{"sku":"PX-101","seller":"Northline","day":"2030-05-14","cents":14500,"qty":16,"change":-1000,"stock_change":3}
```

## Verification

```sh
python -m pytest -q
```

Optional browser regression with Google Chrome installed and a freshly seeded server running:

```sh
python -m pip install playwright==1.66.0
python browser_check.py
```

The browser script refreshes both screenshots. Use `TRACKER_PORT` to select another local port.

| Local verification | Observed result |
| --- | --- |
| Windows, Python 3.13, [pytest](test_tracker.py) | 30 passed, covering parsing, HTTP retries, invalid data, replay, SQL, scheduling, API and report contents |
| Headless Google Chrome via Playwright | 42 and 21 chart points, search, filtering, sold-out state, log, two downloads and 390 px viewport check passed |
| Loopback HTTP ingestion | 336 paired observations, one repeated record and one invalid price on initial import |
| Docker Desktop Linux engine | Image built, dashboard browser checks passed, API returned eight products and HTTP replay succeeded |

This is a local, single-user portfolio project. The dates are fictional and collection timestamps are real. There is no live retail integration, authentication, background service installation or production load testing. The scheduler advances simulated time and is opt-in.
