# sumo-gui görünümü

Simülasyonu izlerken haritayı okunur yapan dosyalar. Yalnızca ekrana çizilir; ölçümleri ve sonuçları değiştirmez.

| Dosya | İçerik |
|---|---|
| `background.add.xml` | Binalar, parklar ve ağaçlar. `map.osm`'den `build_net.sh` üretir. |
| `background.typ.xml` | OSM'deki hangi nesnelerin çizileceği ve renkleri |
| `labels.add.xml` | Kavşak etiketleri: J1 Ethem Efendi, J2 Caddebostan İskele, J3 Ömerpaşa, J4 Tütüncü Mehmet Efendi |
| `sunum.view.xml` | Görünüm ayarları |
| `izle.sh` | Bir senaryoyu bu görünümle açar |

## Sabit planla izlemek

Docker gerekmez:

```
bash sumo/gui/izle.sh surge          # normal, surge ya da lane_closure
```

Yeşil ▶ ile başlat. Hızı üstteki **Delay** kutusundan ayarla.

## Adaptif kontrolle izlemek

En kısa yol, depo kökünden (Docker açık olmalı):

```
bash demo.sh                 # surge, adaptif
bash demo.sh lane_closure    # başka bir senaryo
bash demo.sh surge fixed     # karşılaştırma için sabit plan
bash demo.sh stop            # konteynerleri durdurur
```

`demo.sh` döngüyü başlatır, Spark'ın hazır olmasını bekler, Grafana'yı tarayıcıda açar ve koşuyu her seferinde yeni bir adla başlatır. Aynısını elle yapmak için önce döngüyü Docker'da başlat, sonra koşuyu kendi bilgisayarında `--gui` ile aç:

```
docker compose up -d kafka kafka-init clickhouse grafana spark decision_service
.venv/bin/python services/sumo_runner/runner.py --bootstrap localhost:29092 \
  --scenario surge --mode adaptive --seed 2 --sim-speed 10 --run-id demo_1 --gui
```

Aynı anda Grafana'da (http://localhost:3000) "Son koşu (canlı)" seçiliyken plan değişiklikleri panelde de görünür. Her denemede `--run-id`'yi değiştir (`demo_2`, `demo_3`, ...): biten bir koşunun adı yeniden kullanılamaz.

## Ekranda ne var

- **Araçlar hızlarına göre renklenir:** kırmızı duruyor, sarı yavaş, yeşil akıyor. Kuyruklar kırmızı araç dizisi olarak görünür.
- **Kavşaktaki mavi yazı** o an uygulanan plandır: `fixed`, `low`, `medium`, `high`. Adaptif koşuda değiştiği an güncellenir.
- **Durma çizgisindeki renkli çubuklar** ışıklardır: kırmızı, sarı, yeşil.
- **Turkuaz şeritler** kuyruk ve doluluğu ölçen E2 dedektörleridir (70 m).

macOS'ta sumo-gui'yi açmak için XQuartz gerekir. Ayrıca kurulmuş bir `sumo-gui` haritayı gri bırakabilir; `.venv` içindeki kullanılır (`izle.sh` bunu kendisi seçer). `Fontconfig error` uyarısı zararsızdır.
