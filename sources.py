"""Two fictional storefronts. No external sites or services are contacted."""
import asyncio
import json
from datetime import date, timedelta
from typing import Annotated

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

feeds = FastAPI(title="Synthetic storefronts", docs_url=None, redoc_url=None)
START = date(2030, 5, 1)
Day = Annotated[int, Query(ge=0, le=100000)]
CATALOG = [
    ("Arc Studio Headphones", "Audio", 149),
    ("Orbit Mechanical Keyboard", "Office", 109),
    ("Pixelwave 27 Monitor", "Displays", 329),
    ("Drift Wireless Mouse", "Office", 59),
    ("Halo Mini Speaker", "Audio", 89),
    ("Slate USB-C Dock", "Office", 129),
    ("Frame Portable Display", "Displays", 219),
    ("Echo Lite Earbuds", "Audio", 79),
]
SELLERS = ["Northline", "Bluepeak", "Cedar"]
TREND = [12, 12, 10, 14, 11, 8, 8, 5, 9, 7, 4, 2, 6, -4]


def listings(day, vendors):
    for i, (name, category, base) in enumerate(CATALOG):
        for j in vendors:
            delta = TREND[(day + 2*i + 3*j) % 14] + [0, 7, 3][j]
            qty = (day*3 + i*7 + j*5) % 23
            if (day + i) % 14 == 1 or qty < 4:
                qty = 0
            yield dict(sku=f"PX-{101+i}", name=name, category=category,
                       seller=SELLERS[j], price=f"{base+delta}.00", stock=str(qty),
                       day=str(START + timedelta(days=day)))


@feeds.get("/store", response_class=HTMLResponse)
def store(day: Day = 0):
    return "<main>" + "".join(
        '<article class="offer">' + "".join(
            f'<span class="{k}">{v}</span>' for k, v in row.items()
        ) + "</article>" for row in listings(day, [0])
    ) + "</main>"


@feeds.get("/market")
def market(day: Day = 0):
    rows = list(listings(day, [1, 2]))
    if day == 13:
        rows.extend([rows[0], dict(rows[0], price="-1")])
    return {"offers": rows}


def parse(source, text):
    if source == "market":
        rows = json.loads(text)["offers"]
    else:
        rows = [{node.get("class", [""])[0]: node.get_text(strip=True)
                 for node in card.select("span[class]")}
                for card in BeautifulSoup(text, "html.parser").select("article.offer")]
    if not isinstance(rows, list) or not rows:
        raise ValueError("Empty or invalid feed")
    return rows


async def fetch(client, source, day, delay=0.1):
    for attempt in range(3):
        try:
            response = await client.get("/" + source, params={"day": day}, timeout=4)
            response.raise_for_status()
            return parse(source, response.text)
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500 and exc.response.status_code != 429:
                raise
            if attempt == 2:
                raise
            await asyncio.sleep(delay * 2**attempt)
