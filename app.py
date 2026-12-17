from contextlib import asynccontextmanager, closing

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pipeline import DATA, ROOT, collect, connect
from sources import feeds


@asynccontextmanager
async def lifespan(app):
    with closing(connect()) as db:
        if not db.execute("SELECT 1 FROM prices LIMIT 1").fetchone():
            await collect(db, range(14))
    yield


app = FastAPI(title="E-Commerce Intelligence & Price Tracker", version="1.0",
              description="Synthetic daily offers. Monetary values are integer USD cents.",
              lifespan=lifespan, swagger_ui_parameters={"tryItOutEnabled": True})
app.mount("/feeds", feeds)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


class Product(BaseModel):
    sku: str
    name: str
    category: str
    day: str
    sellers: int
    best: int | None
    units: int
    drops: int
    stock_changes: int


class Offer(BaseModel):
    sku: str
    seller: str
    day: str
    cents: int
    qty: int
    change: int | None
    stock_change: int | None


def query(sql, params=()):
    with closing(connect()) as db:
        return [dict(row) for row in db.execute(sql, params)]


def required(rows):
    if not rows:
        raise HTTPException(404, "No observations for this SKU")
    return rows


@app.get("/", include_in_schema=False)
def dashboard():
    return FileResponse(ROOT / "static/index.html")


@app.get("/api/products", tags=["Products"])
def products() -> list[Product]:
    """Latest snapshot. Best price excludes unavailable offers."""
    return query("SELECT * FROM summary ORDER BY sku")


@app.get("/api/products/{sku}/history", tags=["Products"])
def history(sku: str) -> list[Offer]:
    """Price and quantity changes relative to the seller's previous observation."""
    return required(query("SELECT * FROM history WHERE sku=? ORDER BY day,seller", (sku,)))


@app.get("/api/products/{sku}/stock", tags=["Products"])
def stock(sku: str):
    return required(query("SELECT seller,day,qty,stock_change FROM latest WHERE sku=? ORDER BY seller", (sku,)))


@app.get("/api/products/{sku}/comparison", tags=["Products"])
def comparison(sku: str) -> list[Offer]:
    """Available sellers first, then lowest price."""
    return required(query("SELECT * FROM latest WHERE sku=? ORDER BY qty=0,cents,seller", (sku,)))


@app.get("/api/events", tags=["Operations"])
def events(limit: int = Query(50, ge=1, le=500)):
    return query("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))


@app.get("/reports/{kind}", tags=["Operations"])
def download(kind: str):
    if kind not in ("csv", "xlsx"):
        raise HTTPException(404, "Expected csv or xlsx")
    path = DATA / ("offers." + kind)
    if not path.exists():
        raise HTTPException(404, "Run collection first")
    return FileResponse(path, filename=path.name)
