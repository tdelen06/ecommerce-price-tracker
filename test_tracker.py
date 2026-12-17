import asyncio
import csv
import io
from contextlib import closing

import httpx
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

import app
import pipeline
from sources import fetch, listings, market, parse, store


@pytest.fixture
def db(tmp_path):
    with closing(pipeline.connect(tmp_path)) as connection:
        yield connection


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DATA", tmp_path)
    monkeypatch.setattr(app, "connect", lambda: pipeline.connect(tmp_path))
    monkeypatch.setattr(app, "collect", lambda db, days: pipeline.collect(db, days, tmp_path))
    with TestClient(app.app) as session:
        yield session


def test_html_fields():
    rows = parse("store", store(0))
    assert len(rows) == 8
    assert rows[0] == next(listings(0, [0]))


def test_json_contract():
    import json
    assert len(parse("market", json.dumps(market(0)))) == 16


@pytest.mark.parametrize("source,body", [("store", "<html/>"), ("market", "[]"),
                                          ("market", '{"offers":[]}')])
def test_broken_feed(source, body):
    with pytest.raises((TypeError, ValueError)):
        parse(source, body)


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
def test_retry_then_success(error):
    attempts = []

    def respond(request):
        attempts.append(request)
        if len(attempts) == 1:
            raise error("temporary failure")
        return httpx.Response(200, text=store(0))

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond),
                                     base_url="http://demo") as http:
            assert len(await fetch(http, "store", 0, delay=0)) == 8

    asyncio.run(check())
    assert len(attempts) == 2


@pytest.mark.parametrize("status,count", [(404, 1), (429, 3), (503, 3)])
def test_retry_limit(status, count):
    attempts = []

    def respond(request):
        attempts.append(request)
        return httpx.Response(status)

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond),
                                     base_url="http://demo") as http:
            with pytest.raises(httpx.HTTPStatusError):
                await fetch(http, "market", 0, delay=0)

    asyncio.run(check())
    assert len(attempts) == count


@pytest.mark.parametrize("key,value", [("price", "NaN"), ("price", "-1"), ("price", "1.231"),
                                       ("seller", "=SUM(A1)"), ("stock", "-4"), ("day", "bad"),
                                       ("sku", "x"), ("name", "")])
def test_validation(db, key, value):
    row = next(listings(0, [0]))
    pipeline.ingest(db, "store", row["day"], [dict(row, **{key:value})])
    assert db.execute("SELECT rejected FROM events").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM prices").fetchone()[0] == 0


def test_duplicate_and_conflict(db):
    row = next(listings(0, [0]))
    pipeline.ingest(db, "store", row["day"], [row, row, dict(row, price="1.01")])
    assert tuple(db.execute("SELECT added,skipped,rejected FROM events").fetchone()) == (1, 1, 1)
    assert db.execute("SELECT cents FROM prices").fetchone()[0] == 16100


def test_replay_and_integrity(db, tmp_path):
    for _ in range(2):
        asyncio.run(pipeline.collect(db, range(14), tmp_path))
    assert db.execute("SELECT count(*) FROM history").fetchone()[0] == 336
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert db.execute("SELECT sum(skipped) FROM events").fetchone()[0] == 338


def test_lag_and_grouping(db, tmp_path):
    asyncio.run(pipeline.collect(db, [12, 13], tmp_path))
    quote = db.execute("SELECT * FROM latest WHERE seller='Northline' AND sku='PX-101'").fetchone()
    assert (quote["change"], quote["stock_change"]) == (-1000, 3)
    row = db.execute("SELECT * FROM summary WHERE sku='PX-101'").fetchone()
    assert (row["units"], row["drops"], row["best"]) == (37, 3, 14500)


def test_scheduler(db, tmp_path):
    asyncio.run(pipeline.schedule(db, 0, folder=tmp_path, cycles=2))
    assert db.execute("SELECT COUNT(DISTINCT day) FROM prices").fetchone()[0] == 2


def test_one_feed_down(db, tmp_path, monkeypatch):
    async def partial(client, source, day):
        if source == "store":
            raise httpx.ConnectTimeout("offline")
        return market(day)["offers"]

    monkeypatch.setattr(pipeline, "fetch", partial)
    asyncio.run(pipeline.collect(db, [0], tmp_path))
    assert db.execute("SELECT COUNT(*) FROM latest").fetchone()[0] == 16
    assert db.execute("SELECT detail FROM events WHERE source='store'").fetchone()[0] == "ConnectTimeout"


def test_product_api(client):
    products = client.get("/api/products").json()
    assert len(products) == 8
    assert products[2]["best"] is None and products[2]["units"] == 0
    assert sum(p["drops"] for p in products) == 16


def test_history(client):
    rows = client.get("/api/products/PX-101/history").json()
    assert len(rows) == 42
    assert all(r["change"] is None for r in rows[:3])


def test_ranking_and_stock(client):
    base = "/api/products/PX-101/"
    offers = client.get(base + "comparison").json()
    assert [o["seller"] for o in offers] == ["Northline","Bluepeak","Cedar"]
    assert sum(o["qty"] for o in client.get(base + "stock").json()) == 37


def test_events_and_errors(client):
    row = client.get("/api/events?limit=1").json()[0]
    assert (row["skipped"], row["rejected"]) == (1, 1)
    assert client.get("/api/events?limit=0").status_code == 422
    assert client.get("/api/products/missing/history").status_code == 404
    assert client.get("/reports/unknown").status_code == 404


def test_downloads(client):
    rows = list(csv.reader(io.StringIO(client.get("/reports/csv").content.decode("utf-8-sig"))))
    book = load_workbook(io.BytesIO(client.get("/reports/xlsx").content))
    assert len(rows) == book.active.max_row == 25
    assert float(rows[1][5]) == book.active["F2"].value == 145
    book.close()


def test_docs(client):
    assert "swagger-ui" in client.get("/docs").text
    assert "/api/products/{sku}/history" in client.get("/openapi.json").json()["paths"]


def test_invalid_day(client):
    assert client.get("/feeds/market?day=-1").status_code == 422
    assert client.get("/feeds/store?day=999999999").status_code == 422
