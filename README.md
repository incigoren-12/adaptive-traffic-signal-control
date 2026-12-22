# adaptive-traffic-signal-control

Bağdat Caddesi'ndeki (Kadıköy, İstanbul) dört sinyalize kavşak için yoğunluğa göre sinyal planı seçen, gerçek zamana yakın çalışan bir trafik kontrol sistemi. Trafik SUMO ile benzetilir; ölçümler Kafka üzerinden akar, Spark 30 sn'lik pencere ortalamalarını hesaplar, `decision_service` planı seçer ve komut Kafka üzerinden SUMO'ya geri döner. Sonuçlar ClickHouse'ta saklanır ve Grafana'da izlenir.

```
sumo_runner ──traffic.raw──▶ Spark ──traffic.metrics──▶ decision_service
     ▲                                                        │
     └──────────────────────traffic.control───────────────────┘
sumo_runner ──traffic.events──▶ ClickHouse ◀── (bütün topic'ler) ──▶ Grafana
```

## Kurulum

### Gereksinimler

| Araç | Not |
|---|---|
| Docker Desktop | Docker Compose ile gelir. En az 8 GB bellek ve 4 CPU ayrılmalı (Settings → Resources). |
| Git | Depoyu indirmek için |
| Python 3.12 | Yalnızca testler, analiz ve kendi bilgisayarında koşu için. Sistemi çalıştırmak için gerekmez. |

Ekipte kullanılan sürümler ve imaj özetleri (digest) [`docs/VERSIONS.md`](docs/VERSIONS.md)'de. Karşılaştırmak için: `bash scripts/check_versions.sh`.

### Adımlar

```
git clone https://github.com/incigoren-12/adaptive-traffic-signal-control.git
cd adaptive-traffic-signal-control
cp .env.example .env
```

Bütün ayarlar `.env` dosyasındadır; kodda sabit değer yoktur. Varsayılan değerlerle çalışır. Parolaları (`CLICKHOUSE_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`) değiştirmek istersen ilk çalıştırmadan önce değiştir, çünkü ClickHouse ve Grafana parolayı ilk açılışta kaydeder.

## Çalıştırma

### Bütün sistem

Docker Desktop açıkken, depo kökünden:

```
docker compose up -d --build
docker compose ps -a
```

İlk açılışta imajlar indirilip kurulur (birkaç dakika). Spark, Kafka bağlantı paketlerini ilk açılışta indirir; "healthy" olması 1–3 dakika sürebilir.

`docker compose ps -a` çıktısında beklenen durum:

| Servis | Durum |
|---|---|
| `kafka`, `clickhouse`, `grafana`, `spark` | `Up (healthy)` |
| `decision_service` | `Up` |
| `kafka-init` | `Exited (0)`: topic'leri oluşturup çıkar |
| `sumo_runner` | `Up`, koşu bitince `Exited (0)` |

`sumo_runner`, `.env`'deki `SCENARIO`, `MODE`, `SEED` ve `RUN_ID` ile bir koşu yapar ve çıkar. `SIM_SPEED=10` ile bir saatlik simülasyon yaklaşık 6 dakika sürer.

### İzleme

| Ne | Nerede |
|---|---|
| Grafana | http://localhost:3000 (kullanıcı ve parola: `.env`'deki `GRAFANA_ADMIN_USER`, `GRAFANA_ADMIN_PASSWORD`) |
| Koşunun ilerlemesi | `docker compose logs -f sumo_runner` |
| Verilen kararlar | `docker compose logs -f decision_service` |
| ClickHouse | http://localhost:8123/play (tarayıcıda SQL) ya da aşağıdaki komut |

Her koşunun ClickHouse'taki mesaj sayısı (tam bir koşu 14 400 mesajdır):

```
docker compose exec clickhouse sh -c 'clickhouse-client -u "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" -d "$CLICKHOUSE_DB" -q "SELECT run_id, count() FROM raw GROUP BY run_id ORDER BY run_id"'
```

### Tek bir koşu

```
docker compose run --rm -e SCENARIO=surge -e MODE=adaptive -e SEED=1 -e RUN_ID=surge_adaptive_s1 sumo_runner
```

| Ayar | Değerler |
|---|---|
| `SCENARIO` | `normal`, `surge` (ana caddede ani yoğunluk), `lane_closure` (J3 öncesinde şerit kapanması) |
| `MODE` | `adaptive` (planı `decision_service` seçer) ya da sabit bir plan: `fixed`, `low`, `medium`, `high` |
| `SEED` | Trafiği belirler: aynı seed, aynı araçlar |
| `RUN_ID` | Sonuçların klasör adı ve ClickHouse'taki anahtarı. Her koşuda farklı olmalı. |

Çıktılar `results/<RUN_ID>/` klasörüne yazılır: `tripinfo.xml` (SUMO'nun araç bazlı çıktısı) ve `run.json` (koşunun özeti).

### Bütün deneyler (18 koşu)

3 senaryo × 2 mod (`fixed`, `adaptive`) × 3 seed = 18 koşu, toplam yaklaşık 2 saat:

```
bash experiments/run_all.sh
```

Yarıda kalırsa aynı komut kaldığı yerden devam eder. Ayrıntılar: [`experiments/run_all.md`](experiments/run_all.md). Gecikme ölçümü donanıma bağlı olduğu için 18 koşunun hepsi aynı bilgisayarda yapılmalıdır.

### Sonuç analizi

Koşular bittikten sonra, Docker açıkken:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python experiments/analyze.py
```

Tablolar `results/tables.md` ve `results/summary.csv`'ye, grafikler `results/figures/` klasörüne yazılır. Windows'ta `.venv/bin/` yerine `.venv\Scripts\` kullanılır.

### Testler

Docker gerekmez:

```
.venv/bin/python -m pytest
```

### Durdurma

```
docker compose down          # servisleri durdurur, veriler kalır
docker compose down -v       # ClickHouse, Kafka ve Grafana verilerini de siler
```

`results/` klasörü `down -v` ile silinmez.

## Ayarlar

| Dosya | İçerik |
|---|---|
| `.env` | Portlar, parolalar, topic adları, Spark pencere süresi, koşu ayarları, deney listeleri |
| `config/network.yaml` | Kavşaklar, sinyal planları ve dedektörler |
| `config/thresholds.yaml` | `decision_service`'in eşikleri ve karar kuralları |

`config/` altındaki bir dosya değişirse ilgili servis yeniden başlatılmalı, örneğin `docker compose restart decision_service`. `.env`'de `SIM_SPEED` değişirse Spark da kullandığı için konteynerler yeniden oluşturulmalı: `docker compose up -d --force-recreate`.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| `Cannot connect to the Docker daemon` / `failed to connect to the docker API` | Docker Desktop açık değil. Açıp "Engine running" yazmasını bekle. |
| `docker compose build` sırasında pip `ReadTimeoutError` | İnternet geçici olarak yavaş. Aynı komutu tekrar çalıştır; biten adımlar önbellekten gelir. |
| `spark` uzun süre `health: starting` | İlk açılışta paket indiriyor; 3 dakikaya kadar normal. Sürerse: `docker compose logs spark`. |
| Port kullanımda (`port is already allocated`) | Portu kullanan programı kapat ya da `.env`'de `GRAFANA_PORT`, `CLICKHOUSE_HTTP_PORT` vb. değiştir. |
| `EXPERIMENT_SCENARIOS is missing from .env` | `.env` eski. Eksik satırları ekle: `grep '^EXPERIMENT_' .env.example >> .env` |
| Bir koşunun mesaj sayısı 14 400'den fazla | Aynı `RUN_ID` iki kez koşulmuş. `run_all.sh` yarım kalan koşuları kendisi temizler; elle koşulduysa bkz. [`experiments/run_all.md`](experiments/run_all.md). |
| Adaptif modda komutların uygulanması geç | Gecikme, simülasyon saniyesi cinsinden `gerçek gecikme × SIM_SPEED` kadardır. Yavaş bir bilgisayarda `.env`'de `SIM_SPEED`'i düşür. |
| macOS'ta koşu yarıda durdu | Bilgisayar uykuya geçmiş olabilir. `caffeinate -i bash experiments/run_all.sh` ile çalıştır ve kapağı kapatma. |

## Klasörler

| Klasör | İçerik |
|---|---|
| `sumo/` | SUMO ağı (OpenStreetMap'ten), sinyal programları, dedektörler ve senaryolar |
| `services/sumo_runner/` | Simülasyonu çalıştırır, ölçümleri Kafka'ya yazar, komutları uygular |
| `services/spark_streaming/` | 30 sn'lik pencere ortalamaları |
| `services/decision_service/` | Eşiklere göre plan seçimi |
| `clickhouse/` | Tablolar ve Kafka'dan okuma |
| `grafana/` | Veri kaynağı ve panolar |
| `experiments/` | 18 koşuyu yapan betik ve analiz |
| `scripts/` | Topic oluşturma, sürüm kontrolü, sahte veri üreticisi |
| `docs/` | Sürümler ve rapor bölümleri |
| `results/` | Koşuların çıktıları (git'e girmez) |
