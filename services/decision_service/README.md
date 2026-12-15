# decision_service (A4)

Spark'ın `traffic.metrics`'e yazdığı 30 sn'lik pencere ortalamalarını okur, yoğunluk seviyesine göre sinyal planını seçer ve plan değişikliğini `traffic.control`'e yazar. Komutu `sumo_runner` uygular ve `traffic.events`'e bildirir.

Ayarlar `config/decision.yaml` dosyasında. Bir ayar değişirse servisi yeniden başlatmak gerekir: `docker compose restart decision_service`.

## Nasıl karar veriyor?

- **Ölçüt:** `avg_occupancy` (dedektörlerin dolu oranı, 0–1). Kuyruk uzunluğu şerit sayısına bağlı olduğu için kavşaklar arasında karşılaştırılamıyor. Doluluk ise her kavşakta aynı ölçekte.
- **Seviyeler:** 0,18'in altı `low`, 0,18–0,30 arası `medium`, 0,30 ve üstü `high`.
- **Histerezis (0,05):** Plan, seviyeye girerken eşiğe bakar. Seviyeden düşmek için değerin eşiğin 0,05 altına inmesi gerekir. Böylece eşiğin çevresinde plan sürekli gidip gelmez.
- **En kısa süre (240 sn):** Bir plan değişikliğinden sonra en az 240 simülasyon saniyesi yeni değişiklik yapılmaz.
- **Kapsam (`scope: corridor`):** Bir pencerede dört kavşağın ölçümü de gelince karar verilir. En yoğun kavşağın değeri kullanılır ve dört kavşağa aynı plan gönderilir. Böylece döngü süreleri eşit kalır ve ışıklar arasındaki uyum (yeşil dalga) bozulmaz. `scope: junction` yazılırsa her kavşak kendi değerine göre ayrı karar verir.
- Yalnızca plan değiştiğinde komut gönderilir.

## Eşiklerin seçimi

Eşikler, her senaryoyu 3 seed (1, 2, 3) ile çalıştırıp karşılaştırarak seçildi. Değer, araç başına ortalama bekleme ile ağa giriş için bekleme (`waitingTime + departDelay`, tripinfo.xml) toplamı, saniye cinsinden.

| Senaryo | fixed | low | medium | high | Uyarlamalı, junction | **Uyarlamalı, corridor** |
|---|---|---|---|---|---|---|
| normal | 48,3 | 31,0 | 31,4 | 36,7 | 31,8 | **33,1** |
| surge | 137,4 | 127,1 | 95,9 | 38,5 | 48,5 | **38,2** |
| lane_closure | 117,2 | 119,0 | 97,0 | 80,0 | 85,7 | **83,8** |

- Uyarlamalı kontrol sabit plana göre bekleme süresini normalde %31, surge'de %72, lane_closure'da %28 azaltıyor.
- Hiçbir tek plan üç senaryoda birden iyi değil: `low` normalde en iyisi ama surge'de kötü, `high` ise tam tersi. Uyarlamalı kontrol üç senaryoda da en iyi tek plana yakın.
- `junction` kapsamında eşikleri değiştirmek sonuçları tutarsız biçimde oynattı (lane_closure'da 85–127 sn arası). `corridor` kapsamı hem daha iyi hem daha kararlı çıktı.

Docker'da Kafka ve Spark üzerinden uçtan uca koşu (surge, seed 1, SIM_SPEED=10): 52 komutun hepsi uygulandı. Bekleme 37,7 sn. Ölçümden planın uygulanmasına kadar ortalama gecikme 5,8 sn gerçek zaman (`latency` görünümü).

## Çalıştırma

```
docker compose up -d                       # Kafka, Spark, ClickHouse, Grafana, decision_service, sumo_runner
docker compose logs -f decision_service    # verilen kararlar
```

Kendi bilgisayarında (Kafka Docker'da açık olmalı):

```
.venv/bin/python services/decision_service/service.py --bootstrap localhost:29092
```

## Test

Kafka gerekmez:

```
.venv/bin/python -m pytest services/decision_service
```
