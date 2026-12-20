# decision_service (A4)

Spark'ın `traffic.metrics`'e yazdığı 30 sn'lik pencere ortalamalarını okur, yoğunluk seviyesine göre sinyal planını seçer ve plan değişikliğini `traffic.control`'e yazar. Komutu `sumo_runner` uygular ve `traffic.events`'e bildirir. Karar Spark'ta değil, bu serviste verilir.

Ayarlar `config/thresholds.yaml` dosyasında. Bir ayar değişirse servis yeniden başlatılmalı: `docker compose restart decision_service`.

## Kurallar

| Kural | Değer | Anlamı |
|---|---|---|
| `medium_up` | kuyruk 8,0 araç veya doluluk 0,22 | Bir kavşak bu değerlerden birine ulaşırsa orta yoğunlukta |
| `high_up` | kuyruk 15,1 araç veya doluluk 0,31 | Yüksek yoğunluk |
| `down_ratio` | 0,8 | Histerezis: seviyeden düşmek için her ölçüt eşiğin %80'inin altına inmeli |
| `consecutive_windows` | 3 | Değişiklik için art arda 3 pencere aynı yönü (yukarı ya da aşağı) göstermeli |
| `min_control_interval_s` | 120 | İki plan değişikliği arasında en az 120 simülasyon saniyesi |
| `scope` | `corridor` | En yoğun kavşak karar verir, dört kavşağa aynı plan gider |

Seviyeler planlara şöyle bağlı: düşük → `low`, orta → `medium`, yüksek → `high`. Koşu `fixed` planla başlar. `fixed` ile `medium` aynı döngü süresine (90 sn) sahip olduğu için başlangıç seviyesi "orta" kabul edilir. Komut yalnızca plan gerçekten değişince gönderilir.

**Ardışık pencere kuralı:** Art arda gelen 3 pencere, mevcut seviyenin hep aynı tarafında olmalı. Örneğin orta, yüksek, orta pencereleri "en az orta" demektir; sayaç sıfırlanmaz. Plan, bu pencereler içinde mevcut seviyeye en yakın olanına geçer. Bir pencere eksik gelirse sayaç baştan başlar.

## Eşiklerin ölçülmesi

Eşikler tahminle belirlenmedi, ölçüldü. Yöntem:
- S1 normal senaryo, sabit plan, seed 1, 2 ve 3 koşuldu.
- Spark'ınkiyle aynı 30 sn'lik pencereler oluşturuldu.
- İlk 300 sn ısınma süresi olarak çıkarıldı.
- Dört kavşağın 1320 penceresinin **60. yüzdeliği orta**, **85. yüzdeliği yüksek** eşik alındı.

Yeniden ölçmek için:

```
.venv/bin/python services/decision_service/calibrate.py
```

## Neden `corridor`?

Önce her kavşağın kendi kararını verdiği `scope: junction` denendi. Kavşaklar farklı döngü süreleri seçince ardışık ışıklar arasındaki uyum (yeşil dalga) bozuldu. Ayrıca Kafka ve Spark'ın getirdiği gecikmeye karşı çok hassas çıktı. `corridor`'da eşikler yine tek bir kavşağın ne zaman yoğun sayılacağını tanımlar; caddedeki herhangi bir kavşak yoğunsa bütün caddeye o plan verilir.

Araç başına ortalama bekleme süresi (`waitingTime + departDelay`, tripinfo.xml). 3 seed ortalaması, saniye:

| Senaryo | fixed | junction | **corridor** | junction, 50 sn gecikme | corridor, 50 sn gecikme |
|---|---|---|---|---|---|
| normal | 48,3 | 26,9 | **31,9** | 28,2 | 32,0 |
| surge | 137,4 | 96,2 | **53,1** | 152,6 | 54,5 |
| lane_closure | 117,2 | 105,5 | **81,4** | 128,4 | 94,1 |

- Bu değerler Kafka kullanılmadan, aynı karar kodu ve Spark'ınkiyle aynı pencerelerle hesaplandı.
- "50 sn gecikme" sütunları, komutun SUMO'ya 50 simülasyon saniyesi geç ulaştığı durumu gösteriyor. `SIM_SPEED=10` ile Docker'da ölçülen yaklaşık 5 sn'lik gerçek gecikme buna karşılık geliyor.
- Docker'da Kafka ve Spark üzerinden yapılan surge, seed 1 koşusu 87,6 sn verdi. 50 sn gecikmeli çevrimdışı hesap da 87,6 sn verdi; iki yöntem birbiriyle tutarlı.
- Kesin sonuçlar A5'teki 18 koşudan (Docker, Kafka, Spark) gelecek. Bu tablo yalnızca yöntem seçimi içindir.

**Risk:** Gecikme simülasyon saniyesi cinsinden `gerçek gecikme × SIM_SPEED` kadardır. Surge seed 1, 80 sn gecikmede tıkanıyor (295 sn). Deneylerin yapılacağı bilgisayarda gecikme 5 sn'yi belirgin şekilde aşıyorsa `SIM_SPEED` düşürülmeli.

## Çalıştırma

```
docker compose up -d                       # bütün sistem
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
