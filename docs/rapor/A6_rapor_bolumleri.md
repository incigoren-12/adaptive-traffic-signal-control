# Rapor bölümleri: problem, konum, veri ve senaryolar, eşik mantığı

Bu dosya raporun ilk dört bölümünün taslağıdır. Sonuç tabloları 18 deney koşusu bittikten sonra eklenecek (bkz. "Eklenecekler").

## 1. Problem

Sabit zamanlı trafik ışıkları her gün, her saat aynı yeşil süreleriyle çalışır. Trafik ise gün içinde değişir. Yoğun saatte ana caddeye verilen yeşil süre yetmez ve kuyruk büyür. Sakin saatte ise uzun döngü, araçları boş kavşakta gereksiz yere bekletir. Bir kaza ya da yol çalışması şeridi daralttığında sabit plan buna hiç tepki veremez.

Bu projede amaç, kavşaklardan gelen ölçümlere göre sinyal planını kendiliğinden seçen bir sistem kurmak ve bunu sabit planla karşılaştırmaktır. İstenen özellikler:

- **Gerçek zamana yakın:** Ölçümler akış olarak işlenir; karar, trafik değiştikten kısa süre sonra verilir.
- **Açıklanabilir:** Makine öğrenmesi kullanılmaz. Karar, ölçülmüş eşiklere dayanan basit kurallarla verilir ve her kararın gerekçesi kaydedilir.
- **Kararlı:** Plan, kısa süreli dalgalanmalarda sürekli gidip gelmez.
- **Ölçülebilir:** Sabit ve uyarlamalı mod aynı trafik üzerinde (aynı seed) karşılaştırılır.

Gerçek bir kavşakta deney yapmak mümkün olmadığı için trafik SUMO ile benzetilir. Ölçümler Kafka üzerinden akar, Spark 30 saniyelik pencere ortalamalarını hesaplar, ayrı bir karar servisi planı seçer ve komut yine Kafka üzerinden SUMO'ya geri döner. Bütün sonuçlar ClickHouse'a yazılır ve Grafana'da izlenir.

## 2. Konum

Çalışma alanı İstanbul Kadıköy'deki **Bağdat Caddesi**'nin Caddebostan bölümüdür. Bu kesimde cadde tek yönlü ve üç şeritlidir. Art arda dört sinyalize kavşak seçildi:

| Kavşak | Yan sokak | SUMO ışık kimliği |
|---|---|---|
| J1 | Ethem Efendi Caddesi | `455860508` |
| J2 | Caddebostan İskele Sokağı | `2434635741` |
| J3 | Ömerpaşa Sokağı | `455860502` |
| J4 | Tütüncü Mehmet Efendi Caddesi | `2435301488` |

Kavşaklar sürüş yönünde sıralıdır. Aralarındaki kuş uçuşu mesafe J1–J2 yaklaşık 190 m, J2–J3 yaklaşık 295 m, J3–J4 yaklaşık 490 m'dir; incelenen kesim toplam yaklaşık 1 km'dir.

**Neden bu bölge?**
- Ana cadde, yan sokaklara göre çok daha fazla araç taşır. Yeşil süreyi ana cadde ile yan sokak arasında paylaştırmak bu yüzden gerçek bir karar problemidir.
- Kavşaklar birbirine yakın. Bir kavşaktaki kuyruk bir öncekine taşabilir ve ardışık ışıklar arasındaki uyum (yeşil dalga) önemlidir.
- Cadde tek yönlü olduğu için ağ sade kalır; sonuçların nedeni kolayca yorumlanabilir.

**Ağın hazırlanması:**
- Yol verisi OpenStreetMap'ten alındı (`sumo/network/map.osm`) ve `netconvert` ile SUMO ağına çevrildi (`sumo/network/build_net.sh`).
- Kavşak ve plan tanımları tek bir dosyada tutulur: `config/network.yaml`. Işık programları bu dosyadan üretilir (`sumo/network/generate_tls_programs.py`).
- Kavşaklara giren her şeride 70 m uzunluğunda bir alan dedektörü (E2) yerleştirildi; toplam 17 dedektör.

## 3. Veri ve senaryolar

### 3.1 Ölçülen veri

`sumo_runner` her simülasyon saniyesinde, her kavşak için dedektörlerden bir ölçüm alır ve `traffic.raw` konusuna yazar:

| Alan | Anlamı |
|---|---|
| `queue_len` | Dedektörlerde duran (sıkışmış) araç sayısı |
| `waiting_time` | Dedektörlerdeki araçların toplam bekleme süresi (sn) |
| `mean_speed` | Araç ağırlıklı ortalama hız (m/sn) |
| `occupancy` | Dedektör doluluk oranı (0–1) |
| `vehicle_count` | Dedektörlerdeki araç sayısı |
| `active_plan` | O anda uygulanan sinyal planı |

Spark bu ölçümleri kavşak başına 30 saniyelik pencerelerde toplar ve ortalamalarını (`avg_queue`, `avg_wait`, `avg_speed`, `avg_occupancy`) `traffic.metrics` konusuna yazar. Bir saatlik koşuda kavşak başına 3600 ölçüm, toplam 14 400 ölçüm ve kavşak başına 120 pencere oluşur.

Değerlendirme için ayrıca SUMO'nun araç bazlı çıktısı (`tripinfo.xml`) kullanılır. Ana ölçütler araç başına bekleme süresi (`waitingTime`) ve ağa giriş gecikmesidir (`departDelay`). `departDelay`, aracın kuyruk yüzünden ağa giremeyip beklediği süredir ve `waitingTime`'a dahil değildir. Bu ölçüt ayrıca raporlanmazsa en kötü tıkanıklıklar gözden kaçar. Aynı sebeple simülasyon sonunda hâlâ yolda olan araçlar da bekleme süresine dahil edilir. Metriklerin tam tanımları ve hesaplanması `experiments/analyze.py` ile `experiments/README.md`'dedir.

### 3.2 Talep

Trafik, her akış için Poisson gelişleriyle üretilir (SUMO `period="exp(x)"`). Aynı seed her zaman aynı trafiği üretir; bu sayede sabit ve uyarlamalı mod birebir aynı araçlarla karşılaştırılabilir.

Normal talep saatte yaklaşık 2600 araçtır:
- Bağdat Caddesi'ne giren araçlar: saatte yaklaşık 1500 (bunların bir kısmı J1, J3 ve J4'te yan sokaklara döner).
- Yan sokaklardan gelen araçlar: saatte yaklaşık 1100.

### 3.3 Senaryolar

Her senaryo 3600 simülasyon saniyesi (1 saat) sürer.

| Senaryo | Ne oluyor? | Neyi sınıyor? |
|---|---|---|
| **S1 normal** | Bütün saat boyunca dengeli talep | Sakin trafikte uyarlamalı modun sabit plandan kötü olmaması |
| **S2 surge** | 900–2100 sn arasında ana caddedeki düz giden trafik iki katına çıkar | Ani yoğunluğu fark edip uzun döngülü plana geçme |
| **S3 lane_closure** | 900–2100 sn arasında J3 öncesinde üç şeridin ikisi kapanır; talep normaldeki gibidir | Kapasite düşüşüne tepki |

S3'te sağ şerit açık kalır, çünkü Ömerpaşa Sokağı'na dönüş de o şeritten yapılır. Araçlar kapanmadan önce haberdar edilir ve açık şeride geçer.

### 3.4 Deney düzeni

- 3 senaryo × 2 mod (`fixed`, `adaptive`) × 3 seed (1, 2, 3) = **18 koşu**.
- Bütün koşular `experiments/run_all.sh` ile aynı bilgisayarda, `SIM_SPEED=10` ile yapıldı.
- **Isınma:** İlk 300 sn'de ağ henüz boştur. Bu süre bütün metriklerden çıkarılır.
- **Sabit modda** karar servisi çalışmaya devam eder ve kararlarını kaydeder, ama `sumo_runner` bu komutları uygulamaz. Böylece iki modda da aynı sistem çalışır; tek fark komutların uygulanıp uygulanmamasıdır.

## 4. Eşik mantığı

### 4.1 Planlar

Dört plan aynı altı fazlı yapıyı kullanır: ana cadde yeşil, sarı (3 sn), tümü kırmızı (2 sn), yan sokak yeşil, sarı, tümü kırmızı. Planlar yalnızca yeşil sürelerinde farklıdır.

| Plan | Ana cadde yeşil | Yan sokak yeşil | Döngü | Ne zaman? |
|---|---|---|---|---|
| `fixed` | 45 sn | 35 sn | 90 sn | Karşılaştırma için sabit plan |
| `low` | 28 sn | 22 sn | 60 sn | Düşük yoğunluk: kısa döngü, kısa bekleme |
| `medium` | 52 sn | 28 sn | 90 sn | Orta yoğunluk |
| `high` | 82 sn | 28 sn | 120 sn | Yüksek yoğunluk: ana caddeye en uzun yeşil |

Bütün kavşaklarda ofset 0'dır. Dört kavşak aynı planı çalıştırdığında döngüler eşit kalır ve ardışık ışıklar arasındaki uyum korunur.

Plan değişikliği hemen uygulanmaz. `sumo_runner`, komutu bir sonraki fazın başında uygular ve o faz yeni planın süresiyle başlar. Böylece çalışmakta olan bir faz yarıda kesilmez.

### 4.2 Eşiklerin belirlenmesi

Eşikler tahminle değil, ölçümle belirlendi:
1. S1 normal senaryo sabit planla seed 1, 2 ve 3 için koşuldu.
2. Spark'ınkiyle aynı 30 sn'lik pencereler oluşturuldu; ilk 300 sn çıkarıldı.
3. Dört kavşağın toplam 1320 penceresinde kuyruk ve doluluk değerlerinin **60. yüzdeliği "orta"**, **85. yüzdeliği "yüksek"** eşiği alındı.

| Seviye | Kuyruk (`avg_queue`) | Doluluk (`avg_occupancy`) |
|---|---|---|
| Orta (`medium_up`) | 8,0 araç | 0,22 |
| Yüksek (`high_up`) | 15,1 araç | 0,31 |

Yani normal bir saatte her ölçüt, pencerelerin yaklaşık %40'ında orta, %15'inde yüksek eşiğe ulaşır. Eşikler `config/thresholds.yaml` dosyasındadır; kodda sabit değer yoktur. `services/decision_service/calibrate.py` ile yeniden ölçülebilir.

### 4.3 Karar kuralları

Karar Spark'ta değil, ayrı bir servis olan `decision_service`'te verilir. Servis her 30 sn'lik pencere için şu kuralları uygular:

1. **Seviye bulma:** Ölçütlerden **herhangi biri** eşiğe ulaşırsa o seviyeye çıkılır. Örneğin kuyruk 15,1 aracı geçerse doluluk düşük olsa bile yoğunluk "yüksek"tir.
2. **Histerezis:** Bir seviyeden aşağı inmek için **bütün** ölçütlerin eşiğin %80'inin (`down_ratio: 0,8`) altına düşmesi gerekir. Örneğin yüksekten inmek için kuyruk 12,1 aracın, doluluk 0,248'in altında olmalıdır. Böylece eşik çevresinde dolaşan bir değer planı sürekli değiştirmez.
3. **Art arda 3 pencere:** Plan ancak art arda 3 pencere (90 simülasyon saniyesi) mevcut seviyenin hep aynı tarafını (hep yukarı ya da hep aşağı) gösterirse değişir. Yeni plan, bu pencereler içinde mevcut seviyeye en yakın olandır. Bir pencere eksik gelirse sayaç baştan başlar.
4. **En kısa süre:** İki plan değişikliği arasında en az 120 simülasyon saniyesi olmalıdır. Bu süre dolmadan koşul sağlanırsa sayaç korunur ve süre dolunca plan değişir.
5. **Koridor kararı (`scope: corridor`):** Dört kavşağın aynı pencereye ait ölçümleri gelince her ölçütün en büyük değeri (en yoğun kavşak) alınır. Karar bu değerlere göre verilir ve dört kavşağa aynı plan gönderilir.

Her kararın gerekçesi kaydedilir. Örnek: `HIGH x3: queue=16.20, occupancy=0.33 (busiest J3): medium -> high`.

### 4.4 Durum diyagramı

Koşu `fixed` planla başlar. `fixed` ile `medium` aynı döngü süresine (90 sn) sahip olduğu için başlangıç seviyesi "orta" kabul edilir. Okların üzerindeki koşul art arda 3 pencere boyunca sağlanmalı ve son değişiklikten beri en az 120 sn geçmiş olmalıdır.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> ORTA: başlangıç (fixed = orta)

    DUSUK: DÜŞÜK (low, 60 sn)
    ORTA: ORTA (medium, 90 sn)
    YUKSEK: YÜKSEK (high, 120 sn)

    DUSUK --> ORTA: kuyruk ≥ 8,0 veya doluluk ≥ 0,22
    DUSUK --> YUKSEK: kuyruk ≥ 15,1 veya doluluk ≥ 0,31
    ORTA --> YUKSEK: kuyruk ≥ 15,1 veya doluluk ≥ 0,31
    YUKSEK --> ORTA: kuyruk < 12,1 ve doluluk < 0,248
    YUKSEK --> DUSUK: kuyruk < 6,4 ve doluluk < 0,176
    ORTA --> DUSUK: kuyruk < 6,4 ve doluluk < 0,176
```

Notlar:
- Yukarı çıkışta 3 pencerenin bazıları orta, bazıları yüksek gösterirse plan bir basamak (ortaya) çıkar. Aşağı inişte de aynı şekilde mevcut seviyeye en yakın basamağa inilir.
- Komut yalnızca plan gerçekten değişince gönderilir. Başlangıçta seviye "orta" olduğu halde plan `fixed` olduğu için, ilk "orta" kararı `fixed → medium` komutu üretir.

### 4.5 Neden koridor kararı?

Önce her kavşağın kendi ölçümüne göre karar verdiği `scope: junction` denendi. Kavşaklar farklı döngü süreleri seçince ardışık ışıklar arasındaki uyum bozuldu. Ayrıca bu yöntem, Kafka ve Spark'ın getirdiği gecikmeye karşı çok hassas çıktı. Koridor kararında eşikler yine tek bir kavşağın ne zaman yoğun sayılacağını tanımlar; caddedeki herhangi bir kavşak yoğunsa bütün caddeye o plan verilir.

Kafka kullanılmadan, aynı karar kodu ve aynı pencerelerle yapılan ön karşılaştırma (araç başına ortalama bekleme, 3 seed ortalaması, sn):

| Senaryo | fixed | junction | corridor | junction, 50 sn gecikme | corridor, 50 sn gecikme |
|---|---|---|---|---|---|
| normal | 48,3 | 26,9 | 31,9 | 28,2 | 32,0 |
| surge | 137,4 | 96,2 | 53,1 | 152,6 | 54,5 |
| lane_closure | 117,2 | 105,5 | 81,4 | 128,4 | 94,1 |

"50 sn gecikme", komutun SUMO'ya 50 simülasyon saniyesi geç ulaştığı durumdur; `SIM_SPEED=10` ile Docker'da ölçülen yaklaşık 5 sn'lik gerçek gecikmeye karşılık gelir. Gecikme altında `junction` yöntemi surge'de sabit plandan bile kötüleşirken `corridor` neredeyse hiç etkilenmedi. Bu yüzden `corridor` seçildi.

## Eklenecekler

18 koşu bittikten sonra:
- Senaryo ve mod başına sonuç tablosu: `experiments/analyze.py`'nin ürettiği `results/tables.md` ve `results/figures/` (3 seed ortalaması ± standart sapma, iyileşme %).
- Uygulanan plan değişikliklerinin sayısı ve uçtan uca gecikme (ClickHouse `latency` görünümü).
- S3 sabit planda koşu başına yaklaşık 3 aracın SUMO tarafından ışınlandığı (teleport) notu.
- **Risk notu:** Gecikme, simülasyon saniyesi cinsinden `gerçek gecikme × SIM_SPEED` kadardır. Ön denemede surge seed 1, 80 sn gecikmede tıkandı. Daha yavaş bir bilgisayarda `SIM_SPEED` düşürülmelidir.
