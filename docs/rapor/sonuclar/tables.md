<!-- experiments/analyze.py tarafından üretildi. İlk 300 sn ısınma süresi metriklerden çıkarıldı. -->

### Normal trafik (normal)

Ortalama ± standart sapma; sabit n=3, adaptif n=3 seed. İyileşme pozitifse adaptif daha iyi.

| Metrik | Birim | Sabit | Adaptif | İyileşme % |
|---|---|---|---|---|
| Bekleme süresi (araç başına) | sn | 47.7 ± 1.6 | 30.4 ± 0.6 | 36.2 |
| Seyahat süresi | sn | 162.8 ± 3.1 | 139.4 ± 1.7 | 14.4 |
| Duruş sayısı (araç başına) |  | 1.74 ± 0.04 | 1.41 ± 0.02 | 19.0 |
| Ortalama hız | m/sn | 7.99 ± 0.08 | 8.83 ± 0.07 | 10.6 |
| Throughput (tamamlanan araç) | araç | 2438 ± 73 | 2444 ± 73 | 0.3 |
| Ağa giriş gecikmesi | sn | 0.5 ± 0.0 | 0.5 ± 0.0 | 0.6 |
| Bitmeyen yolculuk | araç | 108 ± 18 | 99 ± 17 | 8.4 |
| Ortalama kuyruk | araç | 8.4 ± 0.2 | 5.9 ± 0.3 | 28.9 |
| Gecikme, medyan | ms | – | 7032.3 ± 1159.9 | – |
| Gecikme, 95. yüzdelik | ms | – | 7033.7 ± 1159.3 | – |
| Spark işlenen kayıt/sn | kayıt/sn | 518.5 ± 23.9 | 573.7 ± 38.4 | 10.7 |
| En büyük mesaj boşluğu | ms | 178.3 ± 41.4 | 229.7 ± 37.3 | -28.8 |

### Ani yoğunluk (surge)

Ortalama ± standart sapma; sabit n=3, adaptif n=3 seed. İyileşme pozitifse adaptif daha iyi.

| Metrik | Birim | Sabit | Adaptif | İyileşme % |
|---|---|---|---|---|
| Bekleme süresi (araç başına) | sn | 104.9 ± 17.3 | 55.8 ± 29.5 | 46.8 |
| Seyahat süresi | sn | 256.3 ± 25.9 | 178.6 ± 37.2 | 30.3 |
| Duruş sayısı (araç başına) |  | 3.50 ± 0.57 | 1.81 ± 0.41 | 48.3 |
| Ortalama hız | m/sn | 6.26 ± 0.28 | 8.08 ± 0.41 | 29.1 |
| Throughput (tamamlanan araç) | araç | 2704 ± 136 | 2816 ± 63 | 4.2 |
| Ağa giriş gecikmesi | sn | 39.9 ± 16.3 | 0.7 ± 0.3 | 98.2 |
| Bitmeyen yolculuk | araç | 212 ± 70 | 99 ± 4 | 53.1 |
| Ortalama kuyruk | araç | 12.1 ± 0.5 | 7.9 ± 0.7 | 34.5 |
| Gecikme, medyan | ms | – | 10326.3 ± 2197.4 | – |
| Gecikme, 95. yüzdelik | ms | – | 14406.7 ± 6439.8 | – |
| Spark işlenen kayıt/sn | kayıt/sn | 537.5 ± 103.8 | 522.9 ± 72.8 | -2.7 |
| En büyük mesaj boşluğu | ms | 188.0 ± 36.0 | 193.7 ± 49.0 | -3.0 |

### Şerit kapanması (lane_closure)

Ortalama ± standart sapma; sabit n=3, adaptif n=3 seed. İyileşme pozitifse adaptif daha iyi.

| Metrik | Birim | Sabit | Adaptif | İyileşme % |
|---|---|---|---|---|
| Bekleme süresi (araç başına) | sn | 94.4 ± 3.4 | 68.5 ± 3.1 | 27.4 |
| Seyahat süresi | sn | 242.1 ± 5.1 | 195.8 ± 2.7 | 19.1 |
| Duruş sayısı (araç başına) |  | 3.31 ± 0.18 | 2.35 ± 0.06 | 29.1 |
| Ortalama hız | m/sn | 6.45 ± 0.09 | 7.48 ± 0.11 | 16.1 |
| Throughput (tamamlanan araç) | araç | 2432 ± 69 | 2407 ± 70 | -1.0 |
| Ağa giriş gecikmesi | sn | 29.3 ± 9.9 | 30.5 ± 6.2 | -4.1 |
| Bitmeyen yolculuk | araç | 114 ± 14 | 116 ± 8 | -2.0 |
| Ortalama kuyruk | araç | 10.9 ± 0.3 | 7.9 ± 0.4 | 27.4 |
| Gecikme, medyan | ms | – | 7996.7 ± 437.1 | – |
| Gecikme, 95. yüzdelik | ms | – | 9064.0 ± 1622.8 | – |
| Spark işlenen kayıt/sn | kayıt/sn | 518.5 ± 78.9 | 566.5 ± 101.0 | 9.3 |
| En büyük mesaj boşluğu | ms | 171.3 ± 24.0 | 312.3 ± 226.6 | -82.3 |
