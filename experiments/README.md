# Deneyler (A5)

`run_all.sh`, bütün deney koşularını tek komutla, sırayla yapar: 3 senaryo × 2 mod (`fixed`, `adaptive`) × 3 seed (1, 2, 3) = **18 koşu**. `SIM_SPEED=10` ile her koşu yaklaşık 6 dakika sürer, toplam yaklaşık 2 saat.

```
cp .env.example .env              # bir kez
bash experiments/run_all.sh
```

Betik önce Kafka, Spark, ClickHouse, Grafana ve `decision_service`'i başlatır ve hepsinin hazır olmasını bekler. Sonra koşuları sırayla yapar. Koşular sürerken Grafana'dan izlenebilir: http://localhost:3000

## Sonuçlar

Her koşunun adı `<senaryo>_<mod>_s<seed>` biçimindedir, örneğin `surge_adaptive_s2`. Koşunun dosyaları `results/<koşu adı>/` klasörüne yazılır:

| Dosya | İçerik |
|---|---|
| `tripinfo.xml` | SUMO'nun araç bazlı çıktısı (bekleme, seyahat süresi, ...) |
| `run.json` | Koşunun özeti: gönderilen ölçüm sayısı, uygulanan komutlar, süre |
| `runner.log` | `sumo_runner`'ın ekran çıktısı |

Ölçümler, komutlar ve gecikmeler ayrıca ClickHouse'ta `run_id`'ye göre saklanır (`raw`, `metrics`, `control`, `events`, `latency`).

## Yarıda kalırsa

Betiği yeniden çalıştırmak yeterli. `run.json` dosyası olan koşular atlanır, kalan koşulardan devam edilir. Bir koşuyu tekrarlamak için önce o koşunun klasörünü sil, sonra betiği yeniden çalıştır:

```
rm -rf results/surge_adaptive_s2
bash experiments/run_all.sh
```

## Sadece bazı koşular

Listeler `.env` dosyasında (`EXPERIMENT_SCENARIOS`, `EXPERIMENT_MODES`, `EXPERIMENT_SEEDS`). Komut satırında verilen değer `.env`'dekinin önüne geçer:

```
EXPERIMENT_SCENARIOS=surge EXPERIMENT_SEEDS=1 bash experiments/run_all.sh    # 2 koşu
```

## Notlar

- `fixed` modunda da `decision_service` çalışır ve komut üretir (`control` tablosunda görünür), ama `sumo_runner` bu komutları uygulamaz. Böylece iki modda veri hattı aynıdır, yalnızca kontrol farklıdır.
- İki modda da aynı rota dosyaları ve aynı seed'ler kullanılır.
- Koşular arasında `EXPERIMENT_PAUSE_S` saniye beklenir; böylece koşunun son mesajları ClickHouse'a ulaşır.
- Analizde ilk 300 sn ısınma süresi olarak çıkarılmalıdır.
- Gecikme ölçümü donanıma bağlı olduğu için 18 koşunun hepsi aynı bilgisayarda yapılmalıdır.
