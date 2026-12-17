CREATE TABLE IF NOT EXISTS products(
 sku TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sellers(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS prices(
 sku TEXT REFERENCES products, seller TEXT REFERENCES sellers, day TEXT NOT NULL,
 cents INTEGER NOT NULL CHECK(cents > 0), PRIMARY KEY(sku,seller,day));
CREATE TABLE IF NOT EXISTS stocks(
 sku TEXT, seller TEXT, day TEXT, qty INTEGER NOT NULL CHECK(qty >= 0),
 PRIMARY KEY(sku,seller,day), FOREIGN KEY(sku,seller,day) REFERENCES prices);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, collected TEXT DEFAULT CURRENT_TIMESTAMP, day TEXT,
 source TEXT, added INTEGER, skipped INTEGER, rejected INTEGER, detail TEXT);
CREATE VIEW IF NOT EXISTS history AS
 SELECT p.*, s.qty,
 p.cents - LAG(p.cents) OVER w AS change,
 s.qty - LAG(s.qty) OVER w AS stock_change
 FROM prices p JOIN stocks s USING(sku,seller,day)
 WINDOW w AS (PARTITION BY sku,seller ORDER BY day);
CREATE VIEW IF NOT EXISTS latest AS
 SELECT * FROM history WHERE day=(SELECT MAX(day) FROM prices);
CREATE VIEW IF NOT EXISTS summary AS
 SELECT sku,name,category,day,COUNT(*) AS sellers,
 MIN(CASE WHEN qty>0 THEN cents END) AS best,
 SUM(qty) AS units, SUM(CASE WHEN change<0 THEN 1 ELSE 0 END) AS drops,
 SUM(CASE WHEN stock_change!=0 THEN 1 ELSE 0 END) AS stock_changes
 FROM latest JOIN products USING(sku) GROUP BY sku,name,category,day;
