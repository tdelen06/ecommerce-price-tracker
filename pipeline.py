"""Collect daily quotes, validate them and publish consistent reports."""
import argparse
import asyncio
import csv
import os
import re
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from sources import START, feeds, fetch

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("TRACKER_DATA", ROOT / "data"))


def connect(folder=DATA):
    folder.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(folder / "tracker.db", timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript((ROOT / "schema.sql").read_text())
    return db


def validate(row, expected):
    if not isinstance(row, dict):
        raise ValueError("invalid record")
    for field in ("name", "seller", "category"):
        text = row.get(field)
        if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .&-]{0,79}", text):
            raise ValueError("invalid " + field)
    if not re.fullmatch(r"PX-[0-9]{3}", str(row.get("sku"))) or row.get("day") != expected:
        raise ValueError("invalid SKU or date")
    price, stock = str(row.get("price")), str(row.get("stock"))
    if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", price) or Decimal(price) <= 0:
        raise ValueError("invalid price")
    if not re.fullmatch(r"[0-9]{1,6}", stock):
        raise ValueError("invalid stock")
    return int(Decimal(price) * 100), int(stock)


def ingest(db, source, day, rows, error=""):
    added = skipped = rejected = 0
    for row in rows:
        try:
            cents, qty = validate(row, day)
            sku, seller = row["sku"], row["seller"]
            info = (row["name"], row["category"])
            product = db.execute("SELECT name,category FROM products WHERE sku=?", (sku,)).fetchone()
            if product and tuple(product) != info:
                raise ValueError("SKU metadata conflict")
            key = (sku, seller, day)
            old = db.execute("""SELECT cents,qty FROM prices JOIN stocks USING(sku,seller,day)
                                WHERE sku=? AND seller=? AND day=?""", key).fetchone()
            if old:
                if tuple(old) != (cents, qty):
                    raise ValueError("conflicting observation")
                skipped += 1
                continue
            db.execute("INSERT OR IGNORE INTO products VALUES (?,?,?)", (sku, *info))
            db.execute("INSERT OR IGNORE INTO sellers VALUES (?)", (seller,))
            db.execute("INSERT INTO prices VALUES (?,?,?,?)", (*key, cents))
            db.execute("INSERT INTO stocks VALUES (?,?,?,?)", (*key, qty))
            added += 1
        except ValueError as exc:
            rejected += 1
            error = str(exc)
    db.execute("""INSERT INTO events(day,source,added,skipped,rejected,detail)
                  VALUES(?,?,?,?,?,?)""", (day, source, added, skipped, rejected, error))


def export(db, folder):
    rows = db.execute("""SELECT day,sku,name,category,seller,cents,change,qty,stock_change
                         FROM latest JOIN products USING(sku) ORDER BY sku,cents""")
    book = Workbook()
    sheet = book.active
    sheet.title = "Offers"
    sheet.append(["Date","SKU","Product","Category","Seller","USD","Change USD","Units","Unit change"])
    for row in rows:
        values = list(row)
        for idx in (5, 6):
            if values[idx] is not None:
                values[idx] /= 100
        sheet.append(values)
    for cell in sheet[1]:
        cell.font = Font(color="FFFFFF", bold=True)
        cell.fill = PatternFill("solid", fgColor="143C38")
        sheet.column_dimensions[cell.column_letter].width = 34 if cell.column == 3 else 17
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    with (folder / "offers.tmp").open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(sheet.values)
    book.save(folder / "temp.xlsx")
    (folder / "temp.xlsx").replace(folder / "offers.xlsx")
    (folder / "offers.tmp").replace(folder / "offers.csv")


async def collect(db, days, folder=DATA, network=False):
    transport = None if network else httpx.ASGITransport(app=feeds)
    base = "http://127.0.0.1:8765/feeds/" if network else "http://demo/"
    async with httpx.AsyncClient(transport=transport, base_url=base, trust_env=False) as client:
        for index in days:
            day = str(START + timedelta(days=index))
            results = []
            for source in ("store", "market"):
                try:
                    results.append((source, await fetch(client, source, index), ""))
                except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                    results.append((source, [], type(exc).__name__))
            with db:
                db.execute("BEGIN IMMEDIATE")
                for source, rows, error in results:
                    ingest(db, source, day, rows, error)
    export(db, folder)


async def schedule(db, seconds, network=False, folder=DATA, cycles=None):
    while cycles is None or cycles > 0:
        latest = db.execute("SELECT max(day) FROM prices").fetchone()[0]
        index = (date.fromisoformat(latest) - START).days + 1 if latest else 0
        await collect(db, [index], folder, network)
        if cycles is not None:
            cycles -= 1
        if cycles != 0:
            await asyncio.sleep(seconds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--interval", type=int, help="seconds between simulated days")
    parser.add_argument("--http", action="store_true", help="use running localhost feeds")
    args = parser.parse_args()
    with closing(connect()) as connection:
        if args.interval is None:
            asyncio.run(collect(connection, range(14), network=args.http))
        elif args.interval > 0:
            asyncio.run(schedule(connection, args.interval, args.http))
        else:
            parser.error("interval must be positive")
