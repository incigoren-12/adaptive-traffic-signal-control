# sumo_runner (A3)

Bir senaryoyu SUMO'da çalıştırır, ölçümleri Kafka'ya gönderir ve gelen plan değişikliklerini uygular.

| Topic | Yön | İçerik |
|---|---|---|
| `traffic.raw` | gönderir | Her simülasyon saniyesinde kavşak başına bir ölçüm (J1–J4) |
| `traffic.control` | okur | `decision_service`'in plan değiştirme komutları (yalnızca `MODE=adaptive`) |
| `traffic.events` | gönderir | Komutun SUMO'da uygulandığı an (gecikme ölçümü için) |

Ölçümler kavşağa giren şeritlerdeki E2 dedektörlerinden gelir:

- `queue_len`: kuyrukta duran araç sayısı
- `waiting_time`: bu araçların bekleme sürelerinin toplamı (sn)
- `mean_speed`: dedektörlerdeki araçların ortalama hızı (m/sn). Araç yoksa hız sınırı yazılır.
- `occupancy`: dedektör uzunluğunun araçlarla dolu oranı, şeritlerin ortalaması (0–1)
- `vehicle_count`: dedektörlerdeki araç sayısı

**Plan değişimi:** Bütün planlarda faz sırası aynıdır, yalnızca yeşil süreleri değişir. Komut bir sonraki faz başlarken uygulanır ve o faz yeni planın süresiyle başlar. Böylece hiçbir faz yarıda kesilmez. En uzun bekleme, o anki fazın süresi kadardır (sabit planda en fazla 45 sn simülasyon süresi).

## Çalıştırma

Ayarlar `.env` dosyasındaki `SCENARIO`, `MODE`, `SEED`, `SIM_SPEED` ve `RUN_ID` değerlerinden gelir. `MODE` için `adaptive` ya da bir plan adı (`fixed`, `low`, `medium`, `high`) yazılır. Plan adı yazılırsa bütün koşu o planla yapılır ve komutlar yok sayılır.

```
docker compose up -d                       # .env'deki koşu
docker compose run --rm -e SCENARIO=surge -e MODE=fixed -e RUN_ID=surge_fixed_s1 sumo_runner
```

Kendi bilgisayarında, sumo-gui ile izleyerek (Kafka Docker'da açık olmalı):

```
.venv/bin/python services/sumo_runner/runner.py --bootstrap localhost:29092 --scenario surge --mode adaptive --seed 1 --sim-speed 10 --gui
```

`--gui` ile harita binalar, kavşak adları ve her kavşağın o an uyguladığı planla açılır (bkz. [`sumo/gui`](../../sumo/gui/README.md)).

Çıktılar `results/<RUN_ID>/` klasörüne yazılır: `tripinfo.xml` (SUMO) ve `run.json` (koşunun özeti).

Koşu şu durumlarda başlamaz, çünkü verisi başka bir koşununkiyle karışırdı:
- **`results/<RUN_ID>/run.json` zaten var:** Bu adla bitmiş bir koşu var. Başka bir `RUN_ID` kullan ya da klasörü ve ClickHouse'taki satırlarını sil. `experiments/run_all.sh` ikisini de kendisi yapar.
- **`SIM_SPEED` 0 ya da `.env`'dekinden farklı:** Spark olay zamanını `.env`'deki `SIM_SPEED` ile hesaplar. Farklı bir hızla gelen veriyi geç gelmiş sayıp atar. Hızı değiştirmek için `.env`'i değiştir ve konteynerleri yeniden oluştur (`docker compose up -d --force-recreate`). `0` (olabildiğince hızlı) yalnızca Kafka'sız çalıştırmalar, örneğin testler içindir.

Komutlar her başlangıçta yeni bir Kafka tüketici grubuyla, yalnızca koşu başladıktan sonra gönderilenler okunur. Aynı adla yapılan önceki bir denemenin komutları uygulanmaz.

## Test

Kafka gerekmez:

```
.venv/bin/python -m pytest services/sumo_runner
```
