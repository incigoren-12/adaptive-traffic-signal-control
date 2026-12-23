# 18 deney koşusunun sonuçları

`experiments/analyze.py`'nin 18 koşu (3 senaryo × 2 mod × 3 seed, `SIM_SPEED=10`) için ürettiği çıktıların kopyası. Koşu klasörleri (`results/<koşu>/`) ve ClickHouse verisi büyük olduğu için depoya konmadı; bu dosyalar raporun 5. bölümündeki değerlerin kaynağıdır.

| Dosya | İçerik |
|---|---|
| `tables.md` | Rapordaki tablolar: senaryo başına sabit ve adaptif mod, ortalama ± std, iyileşme % |
| `summary.csv` | Aynı değerler, makinece okunur |
| `runs.csv` | Her koşu için bir satır, bütün metrikler |
| `continuity.csv` | Her koşu ve kavşakta mesaj sayısı, tekrar eden mesaj, en büyük boşluk |
| `figures/*.png` | Ortalama ± 1 std hata çubuklu grafikler |

Yeniden üretmek için: 18 koşuyu `experiments/run_all.sh` ile yap, sonra `experiments/analyze.py`'yi çalıştır ve `results/` altındaki aynı adlı dosyaları buraya kopyala.
