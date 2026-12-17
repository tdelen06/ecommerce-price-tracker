# E-Commerce Intelligence & Price Tracker — mülakat rehberi

## 60 saniyelik anlatım

“Bir ürünün en ucuz ilanıyla satın alınabilen en ucuz teklifin farklı olabileceğini göstermek istedim. İki sentetik mağazanın HTML ve JSON verilerini Python ile ortak biçime dönüştürdüm. Fiyat ve stok geçmişini SQLite'ta sakladım. Önceki gözleme göre değişimi SQL ile hesapladım. FastAPI üzerinden sonuçları bir dashboard'a ve Excel raporuna bağladım. Aynı veri ikinci defa geldiğinde geçmişin şişmediğini, hatalı fiyatları ve stok tükenmesini test ettim.”

Bu anlatımı kendi katkına göre uyarla. Kod üretiminde yapay zekâ desteğini açıkça belirt. Görüşmeden önce aşağıdaki alıştırmaları kendin çalıştır. Canlı mağaza entegrasyonu, yüksek trafik ve gerçek satış sonuçları hakkında doğrulanmamış iddialarda bulunma.

## 1. Bir kaydı baştan sona izle

[Kurulumdan](README.md#quick-start) sonra tarayıcıda [HTML mağazasını](http://127.0.0.1:8765/feeds/store?day=13) ve [JSON kaynağını](http://127.0.0.1:8765/feeds/market?day=13) aç. Gün numarası sıfırdan başlar. 13 sayısı 14 Mayıs 2030 anlamına gelir.

1. [sources.py](sources.py) içinde `fetch` yanıtı alır. `parse`, HTML'de her `article.offer` kartını ayrı okur. Böylece eksik fiyat, sonraki ürünün adıyla eşleşmez. JSON tarafında `offers` dizisini alır.
2. [pipeline.py](pipeline.py) içindeki `validate`, önce alanları ve biçimi kontrol eder. `Decimal("145.00")` değeri 100 ile çarpılarak 14500 sent olur. Negatif fiyat reddedilir. Stok sıfır olabilir.
3. `ingest` aynı SKU, satıcı ve tarihteki önceki kaydı arar. Aynı değer geldiyse atlar. Farklı değer geldiyse geçmişi sessizce değiştirmeden çakışmayı bildirir.
4. [schema.sql](schema.sql) içindeki `history` görünümü fiyat ve stok tablolarını birleştirir. Northline için 15500 sentten 14500 sente geçiş −1000 sent, yani 10 dolar düşüştür.
5. [FastAPI karşılaştırması](http://127.0.0.1:8765/api/products/PX-101/comparison) kuruş cinsinden sayılar döndürür. [Dashboard](static/dashboard.js) sunumda dolara çevirir. Excel ve CSV de dolar kullanır.

## 2. Python ve veri toplama

**Neden async kullanıyorsun?** Ağ yanıtını beklerken olay döngüsü başka işlere zaman ayırabilir. Bu sürüm kaynakları sırayla çağırıyor. `async` yazmak tek başına paralellik sağlamaz. Çok kaynak eklenirse sınırlı eşzamanlılık, kaynak başına hız sınırı ve toplam istek bütçesi düşünürüm.

**Neden hem HTML hem JSON?** JSON'da alanların adları açıkça tanımlıdır. HTML'de seçiciler sayfa düzenine bağlıdır. Sınıf adları değişirse ayrıştırıcı boş sonuç döndürebilir. Boş listeyi hata olarak kaydediyorum. JavaScript ile sonradan yüklenen sayfalar bu ayrıştırıcının kapsamı dışında.

**Bağlantı kesilirse ne olur?** HTTP modunda ağ işlemi başına dört saniye zaman aşımı var. Bağlantı hataları, 429 ve 5xx için toplam üç deneme yapılır. Beklemeler 0,1 ve 0,2 saniyedir. 404 için tekrar yapılmaz. Gerçek serviste `Retry-After` ve rastgele bekleme eklenebilir. Denemeler kayıt oluşturmayan GET istekleri içindir.

**Gerçek mağazalara nasıl geçersin?** Önce erişim izni, kullanım koşulları, robots.txt ve resmi API seçeneklerini kontrol ederim. Uygun bir kaynağa özel ayrıştırıcı, hız sınırı ve örnek yanıt testleri eklerim. Bu demo yalnızca kendi kaynaklarını çağırır.

**Neden float yerine sent?** Ondalıklı değerlerin ikili gösterimi yuvarlama farkı yaratabilir. Para birimi USD ile sınırlı olduğu için iki basamak doğrulayıp tamsayı saklamak karşılaştırmayı kolaylaştırır. Birden fazla para birimi eklenirse kur tarihi ve her para biriminin basamak kuralı da gerekir.

## 3. SQL'i uygulamalı çalış

Proje klasöründe şu komutla veritabanını aç. Python 3.13 ortamını kullan.

```sh
python -m sqlite3 data/tracker.db
```

### Stokta olan en düşük fiyatı bul

```sql
SELECT p.sku, p.name,
       MIN(CASE WHEN l.qty > 0 THEN l.cents END) AS best_cents,
       SUM(l.qty) AS total_units
FROM products AS p
JOIN latest AS l ON p.sku = l.sku
GROUP BY p.sku, p.name
ORDER BY p.sku;
```

`JOIN` ürün adını tekliflerle birleştirir. `GROUP BY` satıcı satırlarını ürün düzeyine indirir. `WHERE qty > 0` yazsaydın tüm stokları tükenen PX-103 kaybolurdu. `CASE` sayesinde ürün tabloda kalır ve fiyatı NULL olur.

### Bir satıcının önceki fiyatını hesapla

```sql
WITH changes AS (
  SELECT sku, seller, day, cents,
         LAG(cents) OVER (PARTITION BY sku, seller ORDER BY day) AS previous
  FROM prices
)
SELECT seller, previous, cents, cents - previous AS delta
FROM changes
WHERE sku = 'PX-101' AND day = '2030-05-14';
```

Tarih filtresini dışarıda uygulamanın nedeni, pencere fonksiyonuna önceki günleri de göstermektir. `PARTITION BY` içinde satıcıyı unutursan başka mağazanın fiyatıyla karşılaştırabilirsin. Eksik tarihlerde `LAG` son gözleme döner. İlk gün için fark NULL olur.

### Mükerrer kaydı araştır

```sql
SELECT sku, seller, day, COUNT(*) AS n
FROM prices
GROUP BY sku, seller, day
HAVING COUNT(*) > 1;
```

Sonuç boş olmalı. Bileşik birincil anahtar veritabanı seviyesinde ikinci kaydı engeller. `events` tablosu gelen tekrarları sayar. Bu iki mekanizma farklı sorulara cevap verir.

**Transaction neden gerekli?** Fiyat yazıldıktan sonra stok yazımı başarısız olursa yarım kayıt kalmamalı. Günlük yazım işlemi tek transaction içinde. Geçersiz satırlar uygulama seviyesinde sayılır. Beklenmeyen SQL hatası günün yazımlarını geri alır. Bir kaynak hiç yanıt vermediyse diğerinin geçerli verisi kaydedilebilir. Böyle bir günde eksik satıcıyı stok sıfır olarak yorumlamamak gerekir.

**SQL injection nasıl önleniyor?** SKU değerleri SQL metnine eklenmeden `WHERE sku=?` üzerinden bağlanıyor. Dinamik kolon sıralaması eklersem izin verilen kolonları listeyle sınırlarım.

## 4. API ve testler

[Swagger UI](http://127.0.0.1:8765/docs) içinde önce `GET /api/products`, ardından `PX-101` ile geçmiş, stok ve karşılaştırma uçlarını çalıştır.

| Deneme | Beklenen sonuç | Açıklama |
| --- | --- | --- |
| PX-101 geçmişi | 42 satır | 14 gün × 3 satıcı |
| PX-101 karşılaştırması | Northline, Bluepeak, Cedar | Stoksuz Cedar en sona gider |
| Bilinmeyen SKU | HTTP 404 | Gözlem bulunamadı |
| /api/events?limit=0 | HTTP 422 | FastAPI parametre sınırı |
| PX-103 | best = null | Satın alınabilir teklif yok |

**Birim testi ile entegrasyon testi arasındaki fark nedir?** `test_html_fields` ayrıştırmayı denetler. `test_replay_and_integrity` kaynakları, veritabanını ve yazma akışını birlikte çalıştırır. `test_downloads` HTTP çıktısını tekrar açarak bir Excel hücresiyle CSV değerini karşılaştırır. Chrome testi kullanıcının ürün seçip dosyayı indirebildiğini sınar.

**Mock neyi kanıtlar?** HTTPX MockTransport sahte zaman aşımı veya 503 üreterek deneme sayısını doğrular. Gerçek internetin kararlılığını ölçmez. `python pipeline.py --http` ise çalışan yerel sunucuya gerçek HTTP isteği yollar.

```sh
python -m pytest -q
python -m pytest -v -k "retry or conflict"
```

Testler kendi geçici klasörlerini kullanır. Fiyat raporuna ait gerçek kullanıcı dosyası gerekmez.

## 5. Görüşme provası

1. **Beş dakika** — PX-101 için fiyat farkını elle hesapla. Stoklu en yüksek fiyat 166, en düşük 145 dolar. Fark 21 dolar. Stoksuz 160 dolarlık satıcının neden ikinci sırada olmadığını açıkla.
2. **On dakika** — `SELECT seller, COUNT(*) FROM latest WHERE change < 0 GROUP BY seller;` çalıştır. Başlangıç örneğinde satırların toplamı 16 olmalı. Bu sayı ürün sayısından büyük olabilir çünkü bir ürün birden fazla satıcıda ucuzlayabilir.
3. **On dakika** — Sunucu çalışırken `python pipeline.py --http` komutunu iki kez çalıştır. `SELECT COUNT(*) FROM prices;` sonucu 336 kalmalı. Günlükteki tekrar sayıları artmalı. Böylece tekrar çalıştırılabilirlik ile günlük kaydı arasındaki farkı göster.
4. **On beş dakika** — Ayrı bir deneme kopyasında sıfır fiyat için test yaz. `test_validation` tablosuna `("price", "0")` ekle. Önce testin geçtiğini doğrula, sonra negatif kontrolünü geçici değiştirip testin hatayı yakaladığını gözle. Sonunda değişikliği geri al.
5. **Tasarım sorusu** — Aynı gün iki fiyat değişirse ne yaparsın? Mevcut anahtar günlük tek kayıt kabul ediyor. Saatlik takip için UTC zaman damgası, kaynak olay kimliği, aynı olayın tekrar gönderilmesine karşı benzersiz anahtar ve zaman aralığına uygun indeks öner.

### Sınırları açıkça söyle

Veriler sentetiktir. Aynı ürünün SKU'su kaynaklar arasında önceden eşleştirilmiştir. Gerçekte barkod, varyant ve paket boyutunu ayrıca doğrulamak gerekir. Zamanlayıcı terminal açıkken çalışır. Her çevrim bir örnek gün ilerler. Otomatik servis kurulmaz. Tek yazıcı varsayımı vardır. Yük testi, canlı pazar yeri bağlantısı ve üretim kimlik doğrulaması yapılmadı.
