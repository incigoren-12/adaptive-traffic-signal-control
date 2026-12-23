# Rapor bölümleri: problem, konum, veri ve senaryolar, eşik mantığı, sonuçlar

Bu dosya raporun problem, konum, veri ve senaryolar, eşik mantığı ve sonuçlar bölümlerinin taslağıdır.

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

Kafka kullanılmadan, aynı karar kodu ve aynı pencerelerle yapılan ön karşılaştırma (araç başına `waitingTime + departDelay`, bütün araçlar, 3 seed ortalaması, sn). Bu tablo yalnızca yöntem seçimi için yapıldı; ölçüt tanımı Bölüm 5'teki tablolardan farklıdır:

| Senaryo | fixed | junction | corridor | junction, 50 sn gecikme | corridor, 50 sn gecikme |
|---|---|---|---|---|---|
| normal | 48,3 | 26,9 | 31,9 | 28,2 | 32,0 |
| surge | 137,4 | 96,2 | 53,1 | 152,6 | 54,5 |
| lane_closure | 117,2 | 105,5 | 81,4 | 128,4 | 94,1 |

"50 sn gecikme", komutun SUMO'ya 50 simülasyon saniyesi geç ulaştığı durumdur; `SIM_SPEED=10` ile Docker'da ölçülen yaklaşık 5 sn'lik gerçek gecikmeye karşılık gelir. Gecikme altında `junction` yöntemi surge'de sabit plandan bile kötüleşirken `corridor` neredeyse hiç etkilenmedi. Bu yüzden `corridor` seçildi.

## 5. Sonuçlar

Sonuçlar 18 koşudan (3 senaryo × 2 mod × 3 seed) gelir. Bütün koşular aynı bilgisayarda, Docker üzerinde, Kafka ve Spark ile uçtan uca, `SIM_SPEED=10` ile yapıldı. Tablolar ve grafikler `experiments/analyze.py` ile üretildi. Koşuların kendisi depoya girmediği için (`results/` git dışında) çıktıların bir kopyası [`sonuclar/`](sonuclar/) klasöründedir: tablolar `tables.md` ve `summary.csv`, koşu başına değerler `runs.csv`, veri sürekliliği `continuity.csv`, grafikler `figures/`. Değerler 3 seed'in ortalaması ± standart sapmasıdır. İlk 300 sn ısınma süresi çıkarılmıştır. İyileşme pozitifse adaptif mod daha iyidir.

Her koşu kavşak başına 3600, toplam 14 400 ölçüm gönderdi ve 18 koşunun hepsinde ClickHouse'a 14 400 ölçüm ulaştı; veri kaybı olmadı. Adaptif koşularda gelen bütün komutlar uygulandı, yok sayılan komut olmadı.

### 5.1 Trafik metrikleri

**Araç başına bekleme süresi (sn)**

| Senaryo | Sabit | Adaptif | İyileşme |
|---|---|---|---|
| Normal | 47,7 ± 1,6 | 30,4 ± 0,6 | %36,2 |
| Ani yoğunluk | 104,9 ± 17,3 | 55,8 ± 29,5 | %46,8 |
| Şerit kapanması | 94,4 ± 3,4 | 68,5 ± 3,1 | %27,4 |

**Diğer metrikler (sabit → adaptif)**

| Metrik | Normal | Ani yoğunluk | Şerit kapanması |
|---|---|---|---|
| Seyahat süresi (sn) | 162,8 → 139,4 (%14,4) | 256,3 → 178,6 (%30,3) | 242,1 → 195,8 (%19,1) |
| Duruş sayısı (araç başına) | 1,74 → 1,41 (%19,0) | 3,50 → 1,81 (%48,3) | 3,31 → 2,35 (%29,1) |
| Ortalama hız (m/sn) | 7,99 → 8,83 (%10,6) | 6,26 → 8,08 (%29,1) | 6,45 → 7,48 (%16,1) |
| Ortalama kuyruk (araç) | 8,4 → 5,9 (%28,9) | 12,1 → 7,9 (%34,5) | 10,9 → 7,9 (%27,4) |
| Ağa giriş gecikmesi (sn) | 0,5 → 0,5 | 39,9 → 0,7 (%98,2) | 29,3 → 30,5 (−%4,1) |
| Tamamlanan araç | 2438 → 2444 (%0,3) | 2704 → 2816 (%4,2) | 2432 → 2407 (−%1,0) |
| Bitmeyen yolculuk (araç) | 108 → 99 | 212 → 99 | 114 → 116 |

**Yorum:**
- **Normal trafikte** adaptif mod bekleme süresini üçte bir oranında azalttı. Sabit plan ana caddeye 45 sn yeşil veriyor. Koşu orta seviyede başladığı ve en yoğun kavşağın ölçümleri düşük seviyeye inme eşiğinin (histerezis) altına hiç inmediği için sistem ilk pencerelerde ana caddeye 52 sn veren `medium` planına geçti ve koşu boyunca orada kaldı. Aynı 90 sn'lik döngüde yeşilin ana caddeye kaydırılması tek başına bu kazancı sağladı. Toplam taşınan araç sayısı değişmedi; kazanç, aynı araçların daha az beklemesinden geliyor.
- **Ani yoğunlukta** en büyük kazanç görüldü. Sabit planda ana caddedeki kuyruk caddenin girişine kadar uzandı ve araçlar ağa ortalama 40 sn geç girebildi. Adaptif mod yoğunluk sırasında `high` planına (ana caddeye 82 sn yeşil) geçerek bu gecikmeyi neredeyse sıfırladı, 112 araç daha fazla yolculuğunu tamamladı.
- **Şerit kapanmasında** bekleme, kuyruk ve duruş sayısı belirgin şekilde azaldı, ama tamamlanan araç sayısı ve ağa giriş gecikmesi değişmedi. Bu senaryoda darboğaz sinyal değil, J3 öncesinde tek şeride inen yoldur. Işık süresi bu kapasiteyi artıramaz; yalnızca kuyruğun kavşaklarda nasıl dağıldığını iyileştirir.

### 5.2 Seed'ler arasındaki fark

Ani yoğunlukta adaptif modun yayılımı büyüktür (± 29,5 sn). Koşu bazında bekleme süreleri:

| Seed | Sabit | Adaptif |
|---|---|---|
| 1 | 109,3 | 89,7 |
| 2 | 119,7 | 36,3 |
| 3 | 85,8 | 41,4 |

Seed 1'de adaptif mod yine sabit plandan iyidir ama kazanç küçüktür. Ön denemelerde de bu seed'in gecikmeye en hassas seed olduğu görülmüştü (Bölüm 4.5): yoğunluğun başında kuyruk çok hızlı büyüdüğü için `high` planına geçiş birkaç döngü geç kalınca kuyruk bir sonraki kavşağa taşıyor ve bir süre geri çekilmiyor. Üç seed'de de adaptif mod sabit plandan daha iyidir.

### 5.3 Gecikme ve veri hattı

| Metrik | Normal | Ani yoğunluk | Şerit kapanması |
|---|---|---|---|
| Uçtan uca gecikme, medyan (sn) | 7,0 ± 1,2 | 10,3 ± 2,2 | 8,0 ± 0,4 |
| Uçtan uca gecikme, 95. yüzdelik (sn) | 7,0 ± 1,2 | 14,4 ± 6,4 | 9,1 ± 1,6 |
| Spark işlenen kayıt/sn | 518–574 | 523–538 | 519–567 |
| En büyük mesaj boşluğu (ms) | 178–230 | 188–194 | 171–312 |

Uçtan uca gecikme, bir kararın dayandığı son ölçümün üretildiği andan komutun SUMO'da uygulandığı ana kadar geçen gerçek süredir (ClickHouse `latency` görünümü). Bu süre şu parçalardan oluşur:
- Spark'ın pencereyi kapatmak için beklediği filigran (watermark, 10 simülasyon saniyesi): `SIM_SPEED=10` ile yaklaşık 1 gerçek saniye,
- Spark'ın tetikleme aralığı (2 sn) ve Kafka üzerinden iletim,
- **komutun bir sonraki fazın başlamasını beklemesi**: fazlar 28–82 simülasyon saniyesi sürdüğü için bu bekleme 0–8 gerçek saniye olabilir. Ani yoğunlukta `high` planındaki uzun fazlar bu yüzden gecikmeyi artırır.

Simülasyon saniyesi cinsinden gecikme `gerçek gecikme × SIM_SPEED` kadardır, yani yaklaşık 70–100 simülasyon saniyesidir. Bu, yaklaşık bir döngü süresine denk gelir. Ön denemelerde 80 simülasyon saniyelik gecikmenin surge seed 1'de tıkanmaya yol açtığı görülmüştü; deneylerde tıkanma olmadı ama seed 1'deki küçük kazanç bu gecikmenin etkisini gösteriyor. Gerçek bir kavşakta simülasyon hızlandırılmadığı için aynı veri hattının gecikmesi bir döngünün çok altında kalır.

Bütün koşularda iki ardışık mesaj arasındaki en büyük boşluk 0,6 sn'nin altındadır; veri akışı kesintisizdir.

### 5.4 Deneylerin geçerliliği

- **Tekrarlanan koşular:** Dört koşu yeniden yapıldı. `normal_adaptive_s1`'in ilk denemesi sistem açılırken başlamıştı. `surge_adaptive_s2`, `surge_fixed_s3` ve `surge_adaptive_s3` sırasında bilgisayar uykuya geçti ve mesaj akışı yaklaşık 1,5 saat kesildi (en büyük mesaj boşluğu ~5,8 milyon ms). Bu koşuların ClickHouse verisi silinip koşular baştan yapıldı. `run_all.sh` artık yarım kalan bir koşunun verisini koşudan önce kendisi temizliyor.
- **Aynı trafik:** Sabit ve adaptif mod aynı seed'lerle, yani birebir aynı araçlarla koşuldu; fark yalnızca sinyal kontrolündendir.
- **Sabit modda da aynı veri hattı:** Sabit modda `decision_service` çalışmaya devam etti ve kararlarını kaydetti; yalnızca `sumo_runner` bu komutları uygulamadı.
- **Sınırlar:** Talep, gerçek sayım verisinden değil, makul varsayımlarla üretildi. Üç seed, sonuçların yönünü göstermek için yeterli ama küçük farkları istatistiksel olarak ayırmak için azdır. Eşikler yalnızca normal senaryonun sabit plan koşularından ölçüldü; diğer senaryolar eşik seçiminde kullanılmadı.

### 5.5 Özet

Adaptif kontrol üç senaryonun hepsinde araç başına bekleme süresini %27–47, ortalama kuyruğu %27–35 azalttı. En büyük kazanç, sabit planın kapasitesinin yetmediği ani yoğunluk senaryosunda görüldü. Şerit kapanmasında sinyal kontrolü kuyruğu azalttı ama yolun düşen kapasitesini telafi edemedi. Veri hattında kayıp olmadı; uçtan uca gecikme 7–10 sn'dir ve simülasyon hızlandırıldığı için sonuçları en çok etkileyen sınır budur.
