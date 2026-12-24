# Rapor bölümleri: yazılım mimarisi, deneysel tasarım, tartışma, üçüncü taraf yazılımlar

Bu dosya, [`A6_rapor_bolumleri.md`](A6_rapor_bolumleri.md) dosyasının devamıdır. Problem, konum, senaryolar, eşik mantığı ve sonuç tabloları (Bölüm 1–5) oradadır.

## 6. Yazılım mimarisi

### 6.1 Genel yapı

Sistem kapalı bir kontrol döngüsüdür: ölçüm, analiz, karar, uygulama. Her adım ayrı bir servistir ve servisler yalnızca Kafka üzerinden haberleşir.

```mermaid
flowchart LR
    R[sumo_runner<br/>SUMO + TraCI] -- traffic.raw --> S[spark<br/>30 sn pencereler]
    S -- traffic.metrics --> D[decision_service<br/>eşik kuralları]
    D -- traffic.control --> R
    R -- traffic.events --> C[(ClickHouse)]
    R -. traffic.raw .-> C
    S -. traffic.metrics .-> C
    D -. traffic.control .-> C
    C --> G[Grafana]
```

Düz çizgiler kontrol döngüsünü ve uygulama kaydını, kesikli çizgiler diğer topic'lerin veritabanına kaydını gösterir. ClickHouse ve Grafana döngünün dışındadır: yavaşlasalar bile kontrol kararı onları beklemez.

| Servis | Görevi | Okur | Yazar |
|---|---|---|---|
| `sumo_runner` | Simülasyonu çalıştırır, her simülasyon saniyesinde ölçer, plan komutunu uygular | `traffic.control` | `traffic.raw`, `traffic.events` |
| `spark` | Ölçümleri 30 sn'lik pencerelerde özetler | `traffic.raw` | `traffic.metrics` |
| `decision_service` | Eşik kurallarıyla planı seçer | `traffic.metrics` | `traffic.control` |
| `kafka` | Mesaj kuyruğu (tek düğüm, KRaft modu) | – | – |
| `kafka-init` | Topic'leri oluşturup çıkar | – | – |
| `clickhouse` | Dört topic'i de kalıcı olarak saklar | dört topic | – |
| `grafana` | Canlı panel | ClickHouse | – |

| Topic | İçerik | Sıklık |
|---|---|---|
| `traffic.raw` | Kuyruk, bekleme, hız, doluluk, araç sayısı, aktif plan | Kavşak başına her simülasyon saniyesinde 1 mesaj |
| `traffic.metrics` | 30 sn'lik pencere ortalamaları | Kavşak başına her pencerede 1 mesaj |
| `traffic.control` | Yeni plan ve gerekçesi | Yalnızca plan değişeceği zaman |
| `traffic.events` | Komutun uygulandığı an | Uygulanan her komut için 1 mesaj |

Bütün topic'ler 3 bölümlüdür (partition) ve mesaj anahtarı kavşak kimliğidir. Kafka sırayı yalnızca bölüm içinde korur; bu anahtar sayesinde bir kavşağın mesajları hep aynı bölüme düşer ve sırayla okunur.

### 6.2 Tasarım kararları

**Analiz ve kontrol ayrıdır.** Spark yalnızca ölçer; yoğunluk seviyesine ve plana `decision_service` karar verir. Eşikler değişince Spark işine dokunulmaz ve karar kuralları Kafka ya da Spark olmadan birim testleriyle sınanabilir.

**Araya Kafka konmuştur.** Servisler birbirini doğrudan çağırmaz. Aynı ölçümü hem Spark hem ClickHouse, birbirinden habersiz okur. Bir servis yeniden başlarsa veri Kafka'da bekler.

**Ayarlar kodun dışındadır.** Portlar, topic adları, pencere süreleri ve koşu ayarları `.env`'den; kavşaklar, planlar ve eşikler `config/` altındaki dosyalardan okunur.

**Bütün sistem tek komutla kalkar.** `docker compose up -d` yedi servisi doğru sırada başlatır. Docker imajları etiket ve digest ile, Python paketleri `requirements.lock` ile sabitlenmiştir; başka bir bilgisayarda aynı sürümler kurulur.

### 6.3 Spark'ta olay zamanı

Spark, pencereleri mesajların taşıdığı olay zamanına göre kapatır ve filigranın (watermark) gerisinde kalan veriyi "geç geldi" diye atar. Simülasyon hızlandırıldığında bu bir sorun doğurur. `SIM_SPEED=10` ile bir saatlik simülasyon 6 dakikada biter. Olay zamanı "koşu başlangıcı + simülasyon saniyesi" alınırsa, koşu bittiğinde olay zamanı gerçek saatten 54 dakika ileride olur. Hemen ardından başlayan koşunun verisi bu yüzden geç sayılır. Geliştirme sırasında bu durum ölçüldü: ikinci koşunun 30 penceresinden yalnızca 3'ü üretildi.

Çözüm olarak Spark işi, koşunun başlangıç anını mesajdan geri hesaplar ve olay zamanını gerçek hızda ilerletir:

```
olay zamanı = koşu başlangıcı (pencere sınırına yuvarlanmış) + simülasyon saniyesi / SIM_SPEED
```

30 simülasyon saniyelik pencere böylece 3 gerçek saniyeye karşılık gelir. Pencereler yine simülasyon zamanına göre 0–30, 30–60, … aralıklarını kapsar; aynı seed her koşuda aynı pencereleri verir.

Sonuçlar `append` modunda yazılır: her pencere kapandığında bir kez yayımlanır ve `decision_service` aynı pencereyi iki kez görmez. Bunun bir sonucu, bir koşunun son penceresinin ancak bir sonraki koşunun verisi gelince kapanmasıdır. Son pencere kontrolü etkilemez, çünkü o anda koşu zaten bitmiştir.

### 6.4 Saklama ve izleme

ClickHouse'ta her topic için üç nesne vardır: topic'i okuyan bir Kafka engine tablosu, asıl veriyi tutan bir MergeTree tablosu ve ikisini bağlayan bir materialized view. Veri aktarmak için ayrıca bir program yazılmamıştır. Bozuk bir mesaj topic'i kilitlemez, atlanır.

Her mesaj, dayandığı ölçümün üretilme anını (`source_produced_at_ms`) yanında taşır. Uçtan uca gecikme bu sayede tek bir çıkarmayla bulunur: `applied_at_ms − source_produced_at_ms`.

Grafana'nın veri kaynağı ve paneli depodaki dosyalardan kurulur, elle ayar gerekmez. Panel 5 saniyede bir yenilenir; kavşakların kuyruğunu, beklemesini ve seçili planını, plan zaman çizelgesini, komutları gerekçeleriyle, gecikmeyi ve saniyede kaydedilen ölçüm sayısını gösterir.

## 7. Deneysel tasarım

### 7.1 Karşılaştırma

Deney, tek bir soruyu yanıtlamak için kuruldu: aynı trafikte, planı yoğunluğa göre seçmek sabit plana göre ne kazandırır?

| | |
|---|---|
| **Değiştirilen** | Kontrol modu: `fixed` (hep 45/35 sn) ya da `adaptive` |
| **Koşullar** | 3 senaryo: normal, ani yoğunluk, şerit kapanması |
| **Tekrar** | Her senaryo ve mod için 3 seed (1, 2, 3) |
| **Aynı tutulan** | Ağ, rota dosyaları, seed, simülasyon hızı, veri hattı, yazılım sürümleri |
| **Toplam** | 3 × 2 × 3 = 18 koşu, her biri 3600 simülasyon saniyesi |

Aynı seed iki modda aynı araçları aynı planlanan saniyede üretir. Bu, araç kimlikleri ve planlanan çıkış zamanları karşılaştırılarak doğrulandı. Sabit modda da bütün servisler çalışır; yalnızca komutlar uygulanmaz.

### 7.2 Metrikler

| Grup | Metrik | Kaynak |
|---|---|---|
| Trafik | Bekleme, seyahat süresi, duruş sayısı, hız, tamamlanan araç, ağa giriş gecikmesi | SUMO `tripinfo.xml` |
| Trafik | Ortalama kuyruk | ClickHouse, `metrics` tablosu |
| Sistem | Uçtan uca gecikme (medyan, 95. yüzdelik) | ClickHouse, `latency` görünümü |
| Sistem | İşlenen kayıt/saniye | Spark ilerleme dosyası |
| Sistem | Ardışık iki mesaj arasındaki en büyük boşluk | ClickHouse, `raw` tablosu |

- İlk 300 saniye ısınma süresi sayılır ve trafik metriklerine katılmaz.
- Bekleme ve duruş sayısına koşu sonunda hâlâ yolda olan araçlar da dahildir. Seyahat süresi ve hız yalnızca tamamlanan yolculuklardan hesaplanır.
- Her senaryo ve mod için 3 seed'in ortalaması ve standart sapması verilir. İyileşme yüzdesi, düşük değerin iyi olduğu metriklerde `(sabit − adaptif) / sabit × 100` ile hesaplanır.

### 7.3 Tekrarlanabilirlik

18 koşunun tamamı ikinci bir bilgisayarda bağımsız olarak yeniden yapıldı. Raporun 5. bölümündeki sonuçlar birinci bilgisayardandır.

| Karşılaştırma | Sonuç |
|---|---|
| Sabit mod (9 koşu) | Trafik metrikleri birebir aynı |
| Adaptif, normal ve şerit kapanması (6 koşu) | Trafik metrikleri birebir aynı |
| Adaptif, ani yoğunluk, seed 1 | Trafik metrikleri birebir aynı |
| Adaptif, ani yoğunluk, seed 2 ve 3 | Yakın: bekleme 36,3 ve 41,4 sn yerine 35,4 ve 38,8 sn |

18 koşunun 16'sı birebir aynı çıktı. Kalan ikisindeki fark beklenen bir durumdur: adaptif modda komutun hangi simülasyon saniyesinde uygulanacağı gerçek gecikmeye bağlıdır, o da bilgisayara göre değişir. Komut bir faz geç uygulanırsa trafik o andan sonra farklı gelişir.

Ayrıca depo boş bir klasöre sıfırdan klonlanıp yalnızca `docker compose up -d` ile başlatıldı. Bütün servisler kalktı ve bir koşu 14 400 ölçümün tamamıyla bitti.

## 8. Tartışma

### 8.1 Kazancın ne kadarı uyumdan geliyor?

Adaptif mod üç senaryoda da beklemeyi azalttı, ama nedeni her senaryoda aynı değildir.

**Normal trafikte** sistem yalnızca bir kez plan değiştirdi: 226–266. saniyede `medium` planına geçti ve sonuna kadar orada kaldı. Isınma süresi çıkarıldığında karşılaştırma aslında iki sabit plan arasındadır: 45/35 sn ile 52/28 sn. %36'lık kazanç bu yüzden trafiğe uyum sağlamanın değil, talebe daha uygun bir planın kazancıdır. Sistemin katkısı, bu planı elle ayar yapılmadan seçmesidir.

**Ani yoğunlukta ve şerit kapanmasında** sistem koşu içinde plan değiştirdi, yani uyum gerçekten devreye girdi. Bu senaryolarda da kazancın ne kadarının `medium` plandan, ne kadarının plan değiştirmekten geldiği ayrıca ölçülmedi. Bunu ayırmak için aynı senaryoların baştan sona `medium` planla da koşulması gerekir.

### 8.2 Kazanç herkese eşit dağılmıyor

Ortalama bekleme, ana cadde ile yan sokak arasındaki farkı gizler. Araçlar ağa girdikleri yola göre ayrıldığında (araç başına bekleme, sn, 3 seed ortalaması):

| Senaryo | Ana cadde: sabit → adaptif | Yan sokak: sabit → adaptif |
|---|---|---|
| Normal | 58,0 → 30,9 | 34,0 → 29,9 |
| Ani yoğunluk | 131,8 → 55,5 | 57,3 → 53,1 |
| Şerit kapanması | 112,7 → 56,6 | **69,8 → 84,6** |

Şerit kapanmasında ana caddenin beklemesi yarıya inerken yan sokaklarınki yaklaşık %21 arttı. Bu, planların yapısıyla uyumludur: `high` planda döngü 90 saniyeden 120 saniyeye uzarken yan sokağın yeşili 35 saniyeden 28 saniyeye iner. Toplamda kazanç vardır, çünkü ana caddeyi kullanan araç sayısı daha fazladır. Gerçek bir uygulamada yan sokaklar için bir üst bekleme sınırı kural olarak eklenebilir.

*(Bu tablo ikinci bilgisayardaki koşulardan hesaplandı. Normal ve şerit kapanması değerleri birinci bilgisayarda da aynıdır; ani yoğunlukta adaptif değerler az farklı olabilir.)*

### 8.3 Ani yoğunlukta seed 1

Ani yoğunlukta adaptif modun standart sapması büyüktür (± 29,5 sn) ve bunun kaynağı tek bir koşudur:

| Seed | `high` planına geçiş | `medium` planına dönüş | Bekleme (sn) |
|---|---|---|---|
| 1 | 1307. sn | Dönmedi | 89,7 |
| 2 | 1764. sn | 2365. sn | 35,4 |
| 3 | 1577. sn | 3018. sn | 38,8 |

*(İkinci bilgisayardaki koşular.)*

Seed 1 `high` planına en erken geçen koşudur, ama talep 2100. saniyede normale döndükten sonra bu plandan hiç çıkmadı. Aşağı inmek için bütün ölçütlerin en yoğun kavşakta bile eşiğin %80'inin altına düşmesi gerekir. Yoğunluk bittikten sonraki 50 pencerenin yalnızca 3'ünde bu koşul sağlandı; seed 2'de 32, seed 3'te 26 pencerede sağlanmıştı.

Bu sonuç histerezisin bedelini gösterir: kural planın gidip gelmesini önler, ama tıkanıklık sürerse sistemi aynı planda tutabilir. `high` planda kalmanın tıkanıklığın nedeni mi, sonucu mu olduğu bu verilerle ayrılamaz. Seed 1'de de adaptif mod sabit plandan iyidir (89,7 sn'ye karşı 109,3 sn).

### 8.4 Gecikme nerede oluşuyor?

İkinci bilgisayarda uygulanan 72 komutun gecikmesi iki parçaya ayrıldı (medyan):

| Parça | Gerçek süre | Simülasyon süresi (`SIM_SPEED=10`) |
|---|---|---|
| Son ölçümden karara: Kafka, Spark ve `decision_service` | 4,2 sn | 42 sn |
| Karardan uygulamaya: sıradaki fazın başlamasını bekleme | 3,6 sn | 36 sn |

Gecikmenin yarısına yakını veri hattından değil, çalışan fazı yarıda kesmeme kuralından gelir. Bu bilinçli bir seçimdir.

Gecikmenin simülasyon saniyesi cinsinden büyük görünmesinin nedeni simülasyonun 10 kat hızlı çalışmasıdır. Veri hattının sabit süreleri (tetikleme aralığı, iletim) gerçek saniyedir, bu yüzden hızlandırılmış simülasyonda 10 katıyla hissedilir. Gerçek zamanlı bir kullanımda bu payın küçülmesi beklenir; bu ayrıca ölçülmedi.

Karar kuralının kendisi de zaman alır: plan, ancak art arda 3 pencere (90 sn) aynı yönü gösterince değişir. Yani sistem ani bir artışa en erken 1,5 dakika sonra tepki verir. Bu, kararlılık için ödenen bedeldir.

### 8.5 Şerit kapanmasında ağa giremeyen araçlar

Şerit kapanmasının adaptif koşularında, seed 2'de 37 ve seed 3'te 22 araç koşu bitene kadar ağa hiç giremedi. SUMO bu araçları `tripinfo.xml`'e yazmadığı için bekleme ortalamasında görünmezler ve adaptif sonucu olduğundan iyi gösterebilirler. Etkisini görmek için bu araçlar, planlanan çıkıştan koşunun sonuna kadar geçen süreyle hesaba katıldı. Bekleme ile ağa giriş gecikmesinin toplamı seed 2'de 92,6 saniyeden 93,7 saniyeye çıktı, seed 3'te değişmedi (107,4 sn). Sabit planda aynı değerler 110,8 ve 137,2 saniyedir; sonucun yönü değişmez.

### 8.6 Sınırlar

- **Talep varsayımsaldır.** Akışlar gerçek sayım verisine dayanmaz. Yüzdeler Bağdat Caddesi için bir tahmin değil, iki kontrol yönteminin aynı koşullardaki farkıdır.
- **Karşılaştırma tek bir sabit planladır.** Sabit plan (45/35 sn) bu talep için en iyilenmiş bir plan değildir. Daha iyi ayarlanmış bir sabit plan farkı küçültür (Bölüm 8.1).
- **Üç seed azdır.** Sonuçların yönü bütün seed'lerde aynıdır, ama özellikle ani yoğunlukta kazancın büyüklüğü belirsizdir.
- **Yayalar, toplu taşıma ve kural ihlalleri** modele dahil değildir.
- **Faz süresi düzeltmesi:** Koşulardan sonra `sumo_runner`'da küçük bir hata düzeltildi; plan değişen faz 1 saniye uzun sürüyordu. Koşular düzeltmeden önceki kodla yapıldı. Bir koşuda en çok 3 plan değişikliği olduğundan etkisinin küçük olması beklenir. Kontrol için normal senaryonun adaptif seed 1 koşusu düzeltilmiş kodla tekrarlandı: araç başına bekleme 29,9 saniyeden 30,2 saniyeye çıktı (yaklaşık %1). Diğer koşular yeniden yapılmadı.
- **Hız ölçümü:** Ham verinin yaklaşık binde birinde ortalama hız sıfırın biraz altında kaydedildi (14 400 ölçümde 6–18 satır). Karar kuralları hızı kullanmaz ve rapordaki hız `tripinfo.xml`'den hesaplanır; sonuçlar etkilenmez.

### 8.7 Geliştirme önerileri

1. Aynı senaryoları baştan sona `medium` ve `high` planlarla koşarak uyumun payını ayırmak.
2. Yan sokaklar için en uzun bekleme sınırı eklemek.
3. `high` planda uzun süre kalındığında `medium`'u yeniden deneyen bir kural eklemek ve seed 1'de sınamak.
4. Talebi gerçek trafik sayımlarıyla ayarlamak.

## 9. Üçüncü taraf yazılımlar ve veri

| Yazılım | Sürüm | Kullanıldığı yer |
|---|---|---|
| Eclipse SUMO (`eclipse-sumo`, `traci`, `sumolib`) | 1.28.0 | Trafik simülasyonu ve Python'dan kontrolü |
| Apache Kafka | 4.1.1 | Mesaj kuyruğu |
| Apache Spark (PySpark) | 4.0.2 | Pencere tabanlı akış işleme |
| `spark-sql-kafka-0-10_2.13` | 4.0.2 | Spark'ın Kafka bağlantısı |
| ClickHouse | 25.8 | Veritabanı |
| Grafana | 12.2.0 | Canlı panel |
| `grafana-clickhouse-datasource` | 4.23.5 | Grafana'nın ClickHouse bağlantısı |
| Python | 3.12 | Servisler ve analiz |
| `confluent-kafka` | 2.6.1 | Python servislerinin Kafka bağlantısı |
| `clickhouse-connect` | 0.8.11 | Analiz betiğinin ClickHouse bağlantısı |
| `pandas` | 2.2.3 | Sonuç tabloları |
| `matplotlib` | 3.9.2 | Sonuç grafikleri |
| `python-dotenv` | 1.0.1 | `.env` okuma |
| `PyYAML` | 6.0.2 | `config/` dosyaları |
| `pytest` | 8.3.3 | Birim testleri |

Docker imajlarının digest değerleri [`docs/VERSIONS.md`](../VERSIONS.md)'dedir. Harita verisi © OpenStreetMap katkıcıları, Open Database License (ODbL) ile lisanslıdır.
