# Adaptif Trafik Sinyal Kontrolü

Bağdat Caddesi'ndeki (Kadıköy, İstanbul) dört kavşağın trafik ışıklarını, ölçülen yoğunluğa göre yöneten bir sistem. Trafik SUMO'da benzetilir. Ölçümler Kafka ve Spark'tan canlı olarak geçer, bir karar servisi ışık planını seçer ve plan simülasyondaki ışıklara uygulanır.

**Sonuç:** Sabit süreli ışıklara göre araç başına bekleme süresi, senaryoya göre **%27 ile %47 arasında** azaldı (18 koşu).

![Grafana paneli: ani yoğunluk koşusunda kuyruk, seçili plan ve komutlar](docs/images/panel.png)

## İçindekiler

- [Hızlı başlangıç](#hızlı-başlangıç)
- [Nasıl çalışır?](#nasıl-çalışır)
- [Sonuçlar](#sonuçlar)
- [Mimari](#mimari)
- [Kurulum](#kurulum)
- [Çalıştırma](#çalıştırma)
- [Ayarlar](#ayarlar)
- [Sorun giderme](#sorun-giderme)
- [Klasörler](#klasörler)
- [Harita ve veri kaynağı](#harita-ve-veri-kaynağı)
- [Üçüncü taraf yazılımlar](#üçüncü-taraf-yazılımlar)

## Hızlı başlangıç

Gerekenler: Git ve açık durumda Docker Desktop (en az 8 GB bellek).

```
git clone <deponun adresi>
cd adaptive-traffic-signal-control
cp .env.example .env
docker compose up -d
```

1. İlk açılışta imajlar iner, bu birkaç dakika sürebilir.
2. http://localhost:3000 adresini aç. Kullanıcı adı ve parola `.env` dosyasındaki `GRAFANA_ADMIN_USER` ve `GRAFANA_ADMIN_PASSWORD` satırlarındadır.
3. "Adaptif Trafik Kontrolü" panosunda koşuyu canlı izle. Bir saatlik trafik yaklaşık 6 dakikada biter.

Durdurmak için: `docker compose down`. Veriler kalır.

## Nasıl çalışır?

1. **Ölç:** `sumo_runner`, her simülasyon saniyesinde dört kavşaktaki kuyruğu, beklemeyi, hızı ve doluluğu ölçer.
2. **Özetle:** Spark, ölçümlerin 30 saniyelik ortalamasını hesaplar.
3. **Karar ver:** `decision_service`, ortalamaları eşiklerle karşılaştırıp planı seçer.
4. **Uygula:** `sumo_runner`, yeni planı sıradaki fazın başında ışıklara uygular.

Makine öğrenmesi kullanılmaz. Her kararın gerekçesi kaydedilir.

### Kavşaklar

![Bağdat Caddesi'ndeki dört kavşağın haritası](docs/images/harita.png)

| Kavşak | Yan sokak |
|---|---|
| J1 | Ethem Efendi Caddesi |
| J2 | Caddebostan İskele Sokağı |
| J3 | Ömerpaşa Sokağı |
| J4 | Tütüncü Mehmet Efendi Caddesi |

### Senaryolar

Her senaryo bir saatlik (3600 saniye) trafiktir.

| Senaryo | Ne olur? |
|---|---|
| `normal` | Bütün saat boyunca dengeli trafik |
| `surge` | 900–2100. saniyeler arasında ana caddede düz giden trafik iki katına çıkar |
| `lane_closure` | 900–2100. saniyeler arasında J3 öncesinde üç şeridin ikisi kapanır |

### Işık planları

| Plan | Ana cadde yeşil | Yan sokak yeşil | Döngü |
|---|---|---|---|
| `fixed` (karşılaştırma için) | 45 sn | 35 sn | 90 sn |
| `low` | 28 sn | 22 sn | 60 sn |
| `medium` | 52 sn | 28 sn | 90 sn |
| `high` | 82 sn | 28 sn | 120 sn |

### Karar kuralları

| Seviye | Kuyruk | Doluluk |
|---|---|---|
| Orta | en az 8,0 araç | en az 0,22 |
| Yüksek | en az 15,1 araç | en az 0,31 |

- **Çıkış:** Ölçütlerden biri eşiğe ulaşırsa o seviye geçerli olur.
- **İniş:** Bütün ölçütler eşiğin %80'inin altına düşmelidir. Böylece plan sürekli gidip gelmez.
- **Kararlılık:** Plan, art arda 3 pencere (90 sn) aynı yönü gösterirse değişir. İki değişiklik arasında en az 120 sn vardır.
- **Ortak karar:** En yoğun kavşağa bakılır ve dört kavşağa aynı plan verilir.

Eşikler, normal senaryonun sabit planlı koşularından ölçüldü (60. ve 85. yüzdelik). Ayrıntılar: [`services/decision_service/README.md`](services/decision_service/README.md).

## Sonuçlar

3 senaryo, 2 mod (sabit ve adaptif) ve 3 seed ile 18 koşu yapıldı. İki mod birebir aynı araçlarla karşılaştırıldı.

![Senaryolara göre araç başına bekleme süresi](docs/rapor/sonuclar/figures/mean_waiting_s.png)

| Araç başına bekleme (sn) | Sabit | Adaptif | İyileşme |
|---|---|---|---|
| Normal | 47,7 ± 1,6 | 30,4 ± 0,6 | %36,2 |
| Ani yoğunluk | 104,9 ± 17,3 | 55,8 ± 29,5 | %46,8 |
| Şerit kapanması | 94,4 ± 3,4 | 68,5 ± 3,1 | %27,4 |

| Ortalama kuyruk (araç) | Sabit | Adaptif | İyileşme |
|---|---|---|---|
| Normal | 8,4 ± 0,2 | 5,9 ± 0,3 | %28,9 |
| Ani yoğunluk | 12,1 ± 0,5 | 7,9 ± 0,7 | %34,5 |
| Şerit kapanması | 10,9 ± 0,3 | 7,9 ± 0,4 | %27,4 |

Değerler 3 seed'in ortalaması ± standart sapmasıdır, ilk 300 saniye (ısınma) dahil değildir. Ölçümden planın uygulanmasına kadar geçen süre (medyan) 7–10 saniyedir ve hiçbir koşuda veri kaybı olmadı.

**Sonuçları okurken:**
- Trafik miktarı gerçek sayım değil, varsayımdır. Yüzdeler Bağdat Caddesi için bir tahmin değil, iki yöntemin aynı koşullardaki farkıdır.
- Normal trafikte sistem bir kez plan değiştirip `medium` planında kaldı. Buradaki kazanç daha uygun bir plandan gelir.
- Şerit kapanmasında ana cadde kazanırken yan sokaklarda bekleme arttı.

Bütün tablolar ve grafikler: [`docs/rapor/sonuclar/`](docs/rapor/sonuclar/).

## Mimari

```mermaid
flowchart LR
    subgraph SIM[Simülasyon ve kontrol]
        R[sumo_runner<br/>SUMO + TraCI]
        D[decision_service<br/>eşik kuralları]
    end
    subgraph AN[Analiz]
        S[spark<br/>30 sn pencereler]
    end
    subgraph DEP[Saklama ve izleme]
        C[(ClickHouse)]
        G[Grafana]
    end
    R -- traffic.raw --> S
    S -- traffic.metrics --> D
    D -- traffic.control --> R
    R -- traffic.events --> C
    R -. traffic.raw .-> C
    S -. traffic.metrics .-> C
    D -. traffic.control .-> C
    C --> G
```

Düz oklar kontrol döngüsünü ve uygulama kaydını, kesikli oklar veritabanına yapılan diğer kayıtları gösterir. ClickHouse dört topic'i de Kafka'dan kendisi okur; Grafana panelleri ClickHouse'tan çizilir.

Analiz ve kontrol ayrı servislerdir: Spark yalnızca ölçer, plan kararı yalnızca `decision_service`'te verilir. Servisler birbirini doğrudan çağırmaz, yalnızca Kafka üzerinden haberleşir.

### Servisler

Hepsi `docker-compose.yml` içinde, tek ağda (`traffic-net`) çalışır ve birbirini servis adıyla bulur. İmajlar etiket ve digest ile sabitlenmiştir (bkz. [`docs/VERSIONS.md`](docs/VERSIONS.md)).

| Servis | İmaj | Görevi | Okur | Yazar | Bilgisayardan erişim |
|---|---|---|---|---|---|
| `kafka` | `apache/kafka:4.1.1` | Mesaj kuyruğu, tek düğüm, KRaft modu (ZooKeeper yok) | – | – | `localhost:29092` |
| `kafka-init` | `apache/kafka:4.1.1` | Dört topic'i oluşturup çıkar (`scripts/create_topics.sh`) | – | – | – |
| `spark` | `apache/spark:4.0.2-scala2.13-java17-python3-ubuntu` | Pencere ortalamaları (Structured Streaming) | `traffic.raw` | `traffic.metrics` | – |
| `decision_service` | `python:3.12-slim` üzerine kurulur | Eşiklere göre plan seçer | `traffic.metrics` | `traffic.control` | – |
| `sumo_runner` | `python:3.12-slim` + SUMO 1.28.0 | Simülasyonu çalıştırır, ölçer, komutu uygular | `traffic.control` | `traffic.raw`, `traffic.events` | – |
| `clickhouse` | `clickhouse/clickhouse-server:25.8` | Dört topic'in kalıcı kaydı | dört topic | – | `localhost:8123` (HTTP), `localhost:9000` |
| `grafana` | `grafana/grafana:12.2.0` | Canlı panel | ClickHouse | – | http://localhost:3000 |

Portlar, topic adları, kullanıcı adları ve parolalar `.env`'den okunur.

### Kafka topic'leri

Hepsi 3 bölümlüdür (partition). Mesaj anahtarı kavşak kimliğidir (`tls_id`), böylece bir kavşağın mesajları her zaman sırayla okunur. Mesajlar JSON'dur.

| Topic | Yazan | Okuyan | Ne zaman | Alanlar |
|---|---|---|---|---|
| `traffic.raw` | `sumo_runner` | `spark`, ClickHouse | Her simülasyon saniyesinde, kavşak başına | `run_id`, `tls_id`, `sim_time`, `event_ts_ms`, `queue_len`, `waiting_time`, `mean_speed`, `occupancy`, `vehicle_count`, `active_plan`, `produced_at_ms` |
| `traffic.metrics` | `spark` | `decision_service`, ClickHouse | Her 30 sn'lik pencere kapanınca, kavşak başına bir kez | `run_id`, `tls_id`, `window_start`, `window_end`, `avg_queue`, `avg_wait`, `avg_speed`, `avg_occupancy`, `max_produced_at_ms`, `computed_at_ms` |
| `traffic.control` | `decision_service` | `sumo_runner`, ClickHouse | Plan değişikliği kararında | `run_id`, `tls_id`, `new_plan`, `reason`, `source_produced_at_ms`, `decided_at_ms` |
| `traffic.events` | `sumo_runner` | ClickHouse | Komut SUMO'da uygulandığında | `run_id`, `tls_id`, `applied_plan`, `sim_time`, `source_produced_at_ms`, `applied_at_ms` |

`source_produced_at_ms`, komuta yol açan son ölçümün üretildiği andır ve mesajdan mesaja taşınır. Uçtan uca gecikme bu yüzden tek bir çıkarmadır: `applied_at_ms − source_produced_at_ms`.

### Zaman ve pencereler

Pencereler simülasyon zamanına göre hesaplanır, bu yüzden aynı seed aynı pencereleri verir. Her koşuda simülasyon zamanı 0'dan başladığı için Spark, olay zamanını koşunun başlangıç anı ile `sim_time`'dan üretir ve `SIM_SPEED`'e göre ölçekler. Bu sayede art arda yapılan koşuların verisi "geç geldi" diye atılmaz. Pencereler `append` modunda yayımlanır: her pencere kapanınca bir kez, yani `decision_service` aynı pencereyi iki kez görmez. Pencere, filigran (watermark) ve tetikleme süreleri `.env`'dedir (`WINDOW_SECONDS`, `WATERMARK_SECONDS`, `TRIGGER_SECONDS`).

Spark, işlenen kayıt/saniye değerlerini `results/spark_progress.jsonl`'e yazar; analiz betiği bu dosyayı kullanır.

### ClickHouse tabloları

`clickhouse/init/01_schema.sql` ilk açılışta otomatik çalışır. Her topic için üç nesne vardır:

| Nesne | Örnek (`raw`) | Görevi |
|---|---|---|
| Kafka engine tablosu | `raw_queue` | Topic'i okur |
| MergeTree tablosu | `raw` | Asıl veri; `ORDER BY (run_id, tls_id, sim_time)` |
| Materialized view | `raw_mv` | Okunan her mesajı `raw`'a yazar |

Tablolar: `raw`, `metrics`, `control`, `events`. `latency` görünümü her uygulanan komutun uçtan uca gecikmesini verir. Bozuk bir mesaj topic'i kilitlemez, atlanır.

### Grafana paneli

Veri kaynağı ve panel `grafana/provisioning/` altındaki dosyalardan kurulur; elle ayar gerekmez. "Adaptif Trafik Kontrolü" panosu 5 saniyede bir yenilenir. Üstteki `run_id` seçicisinden bir koşu ya da "Son koşu (canlı)" seçilir.

| Panel | Gösterdiği |
|---|---|
| Anlık kuyruk, anlık toplam bekleme, seçili plan | Her kavşağın son değerleri |
| Kuyruk uzunluğu, toplam bekleme süresi | Kavşak başına zaman serisi |
| Işık planı zaman çizelgesi | Her kavşağın aktif planı (SABİT, DÜŞÜK, ORTA, YÜKSEK) |
| Kontrol komutları, plan değişikliği | Verilen komutlar ve gerekçeleri |
| Uçtan uca gecikme, gecikme ortancası | Ölçümden komutun uygulanmasına geçen süre |
| İşlenen kayıt / saniye | Kafka'dan geçip ClickHouse'a kaydedilen ham ölçüm sayısı |
| Koşular | ClickHouse'taki bütün koşular |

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
git clone <deponun adresi>
cd adaptive-traffic-signal-control
cp .env.example .env
```

Ayarlar `.env` ve `config/` dosyalarındadır; kodda sabit değer yoktur. Varsayılan değerlerle çalışır. Parolaları (`CLICKHOUSE_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`) değiştirmek istersen ilk çalıştırmadan önce değiştir, çünkü ClickHouse ve Grafana parolayı ilk açılışta kaydeder.

### Python ortamı

Yalnızca testler, analiz ve SUMO penceresi için gerekir.

macOS ve Linux:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows (PowerShell):

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Aşağıdaki komutlarda Windows'ta `.venv/bin/python` yerine `.venv\Scripts\python` yaz. `bash` ile başlayan komutları ve tek tırnak içeren ClickHouse sorgusunu Git Bash'te çalıştır.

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

### SUMO'da izleme

Arabaları ve ışıkları haritada görmek için SUMO penceresi açılabilir. Bunun için bilgisayarda Python paketleri kurulu olmalıdır (bkz. [Python ortamı](#python-ortamı)).

Sabit planla, Docker gerekmeden (Windows'ta Git Bash ile):

```
bash sumo/gui/izle.sh surge
```

Adaptif kontrolle:

```
docker compose up -d kafka kafka-init clickhouse grafana spark decision_service
.venv/bin/python services/sumo_runner/runner.py --bootstrap localhost:29092 --scenario surge --mode adaptive --seed 2 --sim-speed 10 --run-id demo_1 --gui
```

Kavşaklardaki mavi yazı o an uygulanan plandır. Kırmızı araçlar duruyor, yeşil araçlar akıyor demektir. Her denemede yeni bir `--run-id` kullan. Ayrıntılar: [`sumo/gui/README.md`](sumo/gui/README.md).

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
.venv/bin/python experiments/analyze.py
```

Tablolar `results/tables.md` ve `results/summary.csv`'ye, grafikler `results/figures/` klasörüne yazılır.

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
| `results/... already holds a finished run` ve `sumo_runner` hemen kapanıyor | Bu `RUN_ID` ile bir koşu zaten bitmiş. `.env`'de `RUN_ID`'yi değiştirip `docker compose up -d` ile yeniden başlat. |
| Bir koşunun mesaj sayısı 14 400'den fazla | Aynı `RUN_ID` iki kez koşulmuş. `run_all.sh` yarım kalan koşuları kendisi temizler; elle koşulduysa bkz. [`experiments/run_all.md`](experiments/run_all.md). |
| Adaptif modda komutların uygulanması geç | Gecikme, simülasyon saniyesi cinsinden `gerçek gecikme × SIM_SPEED` kadardır. Yavaş bir bilgisayarda `.env`'de `SIM_SPEED`'i düşür. |
| macOS'ta koşu yarıda durdu | Bilgisayar uykuya geçmiş olabilir. `caffeinate -i bash experiments/run_all.sh` ile çalıştır ve kapağı kapatma. |

## Klasörler

| Klasör | İçerik |
|---|---|
| `sumo/` | SUMO ağı (OpenStreetMap'ten), sinyal programları, dedektörler ve senaryolar |
| `sumo/gui/` | SUMO penceresinin görünümü |
| `services/sumo_runner/` | Simülasyonu çalıştırır, ölçümleri Kafka'ya yazar, komutları uygular |
| `services/spark_streaming/` | 30 sn'lik pencere ortalamaları |
| `services/decision_service/` | Eşiklere göre plan seçimi |
| `clickhouse/` | Tablolar ve Kafka'dan okuma |
| `grafana/` | Veri kaynağı ve panolar |
| `experiments/` | 18 koşuyu yapan betik ve analiz |
| `scripts/` | Topic oluşturma, sürüm kontrolü, sahte veri üreticisi |
| `docs/` | Sürümler, rapor bölümleri, sonuç tabloları ve görseller |
| `results/` | Koşuların çıktıları (git'e girmez) |

## Harita ve veri kaynağı

Yol ağı [OpenStreetMap](https://www.openstreetmap.org/copyright)'ten alınmıştır (`sumo/network/map.osm`): Bağdat Caddesi, Kadıköy, İstanbul. Harita verisi © OpenStreetMap katkıcıları, [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/) ile lisanslıdır. SUMO ağı bu dosyadan `sumo/network/build_net.sh` ile yeniden üretilebilir.

Trafik talebi gerçek sayım verisi değildir; senaryo dosyalarında (`sumo/scenarios/`) tanımlanmış varsayımsal akışlardır.

## Üçüncü taraf yazılımlar

| Yazılım | Sürüm | Kullanıldığı yer |
|---|---|---|
| SUMO (`eclipse-sumo`, `traci`, `sumolib`) | 1.28.0 | Trafik simülasyonu ve Python'dan kontrolü |
| Apache Kafka | 4.1.1 | Mesaj kuyruğu |
| Apache Spark (PySpark) | 4.0.2 | Pencere tabanlı akış işleme |
| `spark-sql-kafka-0-10_2.13` | 4.0.2 | Spark'ın Kafka bağlantısı |
| ClickHouse | 25.8 | Veritabanı |
| Grafana | 12.2.0 | Panel |
| `grafana-clickhouse-datasource` | 4.23.5 | Grafana'nın ClickHouse bağlantısı |
| `confluent-kafka` | 2.6.1 | Python servislerinin Kafka bağlantısı |
| `clickhouse-connect` | 0.8.11 | Analiz betiğinin ClickHouse bağlantısı |
| `pandas` | 2.2.3 | Sonuç tabloları |
| `matplotlib` | 3.9.2 | Sonuç grafikleri |
| `python-dotenv` | 1.0.1 | `.env` okuma |
| `PyYAML` | 6.0.2 | `config/` dosyaları |
| `pytest` | 8.3.3 | Birim testleri |

Python paketlerinin bütün alt bağımlılıkları `requirements.lock`'ta sabittir.
