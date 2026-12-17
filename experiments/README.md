# Sonuç analizi (I5)

`analyze.py`, 18 deney koşusunun (3 senaryo × 2 mod × 3 seed) sonuçlarını tablo ve grafiğe çevirir.

## Çalıştırma

Koşular bittikten sonra, Docker açıkken (ClickHouse'a bağlanır), depo kökünden:

```
.venv/bin/python experiments/analyze.py
```

Windows: `.venv\Scripts\python.exe experiments/analyze.py`

ClickHouse olmadan, yalnızca `tripinfo.xml` dosyalarından: `--no-clickhouse`.

Betik `results/` altındaki `<senaryo>_<mod>_s<seed>` adlı klasörleri okur (örn. `surge_adaptive_s1`). Bu biçime uymayan klasörler (`fake_run_s1` gibi) atlanır ve ekrana yazılır.

## Çıktılar (`results/` altında)

| Dosya | İçerik |
|---|---|
| `runs.csv` | Her koşu için bir satır, bütün metrikler |
| `summary.csv` | Senaryo × metrik: sabit ve adaptif modun ortalaması, standart sapması, seed sayısı, iyileşme % |
| `tables.md` | `summary.csv`'nin rapora konacak Markdown tabloları |
| `continuity.csv` | Veri sürekliliği: her koşu ve kavşakta mesaj sayısı, tekrar eden mesaj, ardışık iki mesaj arasındaki en büyük boşluk |
| `figures/*.png` | Ortalama ± 1 std hata çubuklu çubuk grafikleri |

## Tanımlar

İlk 300 sn ısınma süresidir ve trafik metriklerinden çıkarılır (`--warmup` ile değişir).

| Metrik | Kaynak | Tanım |
|---|---|---|
| Bekleme süresi | tripinfo `waitingTime` | Isınmadan sonra yola çıkan araçların ortalaması; koşu bittiğinde hâlâ yolda olan araçlar da dahil |
| Duruş sayısı | tripinfo `waitingCount` | Aynı araçlar |
| Seyahat süresi | tripinfo `duration` | Yalnızca yolculuğunu tamamlayan araçlar (bitmemiş yolculuğun süresi gerçek değil) |
| Ortalama hız | `routeLength / duration` | Yalnızca tamamlanan yolculuklar |
| Throughput | tripinfo `arrival` | Isınmanın sonu ile koşunun sonu arasında varan araç sayısı |
| Ağa giriş gecikmesi | tripinfo `departDelay` | Aracın ağa girmek için beklediği süre; `waitingTime`'a dahil değil |
| Bitmeyen yolculuk | tripinfo `arrival = -1` | Koşu bittiğinde hâlâ yolda olan araç sayısı |
| Ortalama kuyruk | ClickHouse `metrics` | Isınmadan sonra başlayan 30 sn'lik pencerelerin ortalaması, bütün kavşaklar |
| Gecikme medyan / p95 | ClickHouse `latency` | Uygulanan her komut için `applied_at_ms − source_produced_at_ms`; sabit modda komut uygulanmadığı için boş |
| Spark kayıt/sn | `results/spark_progress.jsonl` | Koşu sürerken yazılan satırlardaki `processedRowsPerSecond` ortalaması |
| En büyük mesaj boşluğu | ClickHouse `raw` | Bir kavşağın simülasyon sırasındaki iki ardışık mesajı arasındaki en uzun süre (ms) |

**İyileşme %:** düşük değerin iyi olduğu metriklerde `(sabit − adaptif) / sabit × 100`, yüksek değerin iyi olduğu metriklerde (hız, throughput, Spark kayıt/sn) `(adaptif − sabit) / sabit × 100`. Böylece pozitif değer her zaman adaptifin daha iyi olduğu anlamına gelir.

**Uyarı:** Aynı `RUN_ID` iki kez koşulursa ClickHouse'taki veriler karışır. Betik bunu tekrar eden mesajlardan anlar ve `WARNING` yazar. O koşunun ClickHouse metrikleri kullanılmamalı.

## Test

Docker gerekmez:

```
.venv/bin/python -m pytest experiments
```

ClickHouse sorgularının testleri, projenin şemasını (`clickhouse/init/01_schema.sql`) gömülü bir ClickHouse'ta (`chdb`) çalıştırır. `chdb` kurulu değilse bu testler atlanır: `pip install chdb`.
