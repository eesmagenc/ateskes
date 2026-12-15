# Final doğrulama raporu (Ay 6)

Model: `risk_model_v1` · Oluşturma: `python dogrulama.py` · Tarih: 2026-12-15

## 1. Canlı servis kontrolü (Hafta 22)

| İstek | Durum | Süre (ms) | Özet |
|---|---|---|---|
| `/model-karti` | 200 | 33 | hgb, test ROC-AUC 0.7308 |
| `/risk?lat=37.03&lon=28.35` | 200 | 760 | yontem=kural_v2, seviye=düşük |
| `/risk?lat=37.03&lon=28.35&sicaklik=38&nem=15&ruzgar=35` | 200 | 12 | yontem=kural_v2, seviye=yüksek |
| `/risk?lat=39.92&lon=32.85&sicaklik=30&nem=30&ruzgar=10` | 200 | 11 | yontem=kural_v2, seviye=orta |
| `/risk-haritasi` | 200 | 1535 | 208 hücre |
| `/pilot` | 200 | 329 |  |
| `/senaryolar` | 200 | 5 |  |
| `/senaryolar/yuksek_risk` | 200 | 23 |  |
| `/rota?bas_lat=36.8616&bas_lon=28.2451&hedef_lat=36.8704&hedef_lon=28.2679&senaryo=yuksek_risk` | 200 | 165 |  |
| `/tahliye?senaryo=yuksek_risk&limit=10` | 200 | 508 |  |
| `/mudahale?senaryo=yuksek_risk` | 200 | 404 |  |
| `/tehdit-izgarasi?senaryo=yuksek_risk` | 200 | 73 |  |
| `/rota?bas_lat=40.0&bas_lon=30.0&hedef_lat=36.87&hedef_lon=28.26` | 400 | 7 | Nokta (40.0, 30.0) pilot bölge dışında. Pilot bbox: [36.79,  |

Beklenmeyen hata: **0**. Bbox dışı rota isteğinin 400 dönmesi beklenen davranıştır. `/risk` Mayıs-Ekim dışında kural tabanlı skora düşer (yanıtta `yontem` ve `neden`).

## 2. Model boyutu ve çıkarım süresi

- Dosya: **44.2 KB** (joblib), yükleme 10.0 ms
- Tek hücre tahmini: **3.2 ms**
- Tüm bölge (208 hücre): **3.34 ms**
- Sonuç: model ücretsiz bir sunucuda (512 MB RAM) rahatça çalışır; asıl süre canlı hava isteğinde (~0.5-2 sn, 3 saat önbellekli).

## 3. Gerçek olaylarda model nasıl karar verdi (Hafta 23-24)

Her olay için model **yalnızca olaydan önceki yıllarla** yeniden eğitildi — yani o yangını hiç görmeden tahmin etti.

### Marmaris (Hisarönü-Bayır) yangını — 2021-07-29

- Eğitim: 2019-2020. O gün bölgedeki 208 hücre içinde bu hücre **124. sırada** (en riskli %60).
- Hücrenin riski taban oranın **0.9 katı**; o gün bölge ortalaması 1.7 katı.

| | Sıcaklık | Min nem | Maks rüzgar | FWI | Kuraklık (DC) | Yağışsız gün |
|---|---|---|---|---|---|---|
| O gün | 39.5 | 14.0 | 15.6 | 61.1 | 920.8 | 48.0 |
| Aynı ay normali | 33.1 | 30.2 | 18.2 | 43.5 | 572.7 | 17.0 |

Hücre: %52 orman, %3 maki, ortalama eğim 11.54°, yükseklik 143 m.

Riski en çok yükselten günlük koşullar (o özellik mevsim normaline çekilse risk kaç 'kat' düşerdi):

- `yagissiz_gun` (Son ≥1 mm yağıştan beri geçen gün): −0.3 kat
- `isi` (FWI: ilk yayılma indeksi): −0.2 kat
- `sicaklik_maks` (Günlük en yüksek sıcaklık): −0.0 kat
- `nem_min` (Günlük en düşük bağıl nem): −0.0 kat

### Marmaris (Bördübet) yangını — 2022-06-22

- Eğitim: 2019-2021. O gün bölgedeki 208 hücre içinde bu hücre **29. sırada** (en riskli %14).
- Hücrenin riski taban oranın **2.4 katı**; o gün bölge ortalaması 1.5 katı.

| | Sıcaklık | Min nem | Maks rüzgar | FWI | Kuraklık (DC) | Yağışsız gün |
|---|---|---|---|---|---|---|
| O gün | 32.9 | 28.0 | 29.5 | 51.5 | 546.8 | 8.0 |
| Aynı ay normali | 29.4 | 32.8 | 17.9 | 36.2 | 393.5 | 17.5 |

Hücre: %75 orman, %6 maki, ortalama eğim 12.76°, yükseklik 174 m.

Riski en çok yükselten günlük koşullar (o özellik mevsim normaline çekilse risk kaç 'kat' düşerdi):

- `ruzgar_maks` (Günlük en yüksek rüzgar (10 m)): −0.9 kat
- `yagis` (Günlük toplam yağış): −0.9 kat
- `isi` (FWI: ilk yayılma indeksi): −0.7 kat
- `ruzgar_ort` (Günlük ortalama rüzgar (10 m)): −0.5 kat

## 4. Fiziksel tutarlılık: eğim, yükseklik, rüzgar ve risk (Hafta 24)

Tek özellik 10. yüzdelikten 90. yüzdeliğe çıkarılırken (diğerleri gerçek dağılımında) ortalama göreli risk:

| Özellik | p10 → p90 değeri | Risk @p10 | @p50 | @p90 | Beklenen | Gözlenen | |
|---|---|---|---|---|---|---|---|
| `sicaklik_maks` | 20.6 → 36.8 | 0.82 | 0.84 | 0.84 | + | ≈ | ≈ |
| `nem_min` | 15.0 → 55.0 | 0.97 | 0.82 | 0.74 | - | - | ✓ |
| `ruzgar_maks` | 9.5 → 22.3 | 0.78 | 0.78 | 0.81 | + | ≈ | ≈ |
| `dc` | 114.7 → 1136.4 | 0.83 | 0.83 | 0.95 | + | + | ✓ |
| `fwi` | 4.4 → 57.0 | 0.72 | 0.82 | 0.84 | + | + | ✓ |
| `yagissiz_gun` | 0.0 → 40.0 | 0.86 | 0.86 | 0.87 | + | ≈ | ≈ |
| `egim_ort` | 4.5 → 16.3 | 0.96 | 0.76 | 0.81 | ? | - | ✓ |
| `yukseklik_ort` | 64.8 → 1277.0 | 1.08 | 0.77 | 0.3 | ? | - | ✓ |
| `oran_agac` | 0.2 → 0.9 | 0.86 | 0.88 | 0.82 | + | ≈ | ≈ |
| `oran_yerlesim` | 0.0 → 0.0 | 0.78 | 0.79 | 0.84 | ? | + | ✓ |

`?` = literatürde yönü bölgeye bağlı (ör. yükseklik: Muğla'da kıyıdaki kızılçam kuşağı daha riskli, yüksek kesimler serin/nemli). **Eğim tutuşmayı değil yayılmayı hızlandırır**; bu yüzden risk modelinde zayıf, yayılım modelinde (McArthur kuralı) ve rota motorunda (yol eğimi) güçlü rol oynar — iki model birbirini tamamlar.

## 5. Pilot senaryolar (rota, tahliye, müdahale)

| Senaryo | Süre (ms) | Özet |
|---|---|---|
| dusuk_risk | 603 | tahliye {'ACIL': 0, 'HAZIRLIK': 0, 'IZLE': 0}; müdahale: Armutalan İtfaiye 7.4 km / 8.77 dk |
| yuksek_risk | 1089 | tahliye {'ACIL': 1, 'HAZIRLIK': 11, 'IZLE': 84}; müdahale: İçmeler İtfaiye Müdürlüğü 16.8 km / 26.65 dk |
| hizli_yayilim_dik | 868 | tahliye {'ACIL': 0, 'HAZIRLIK': 15, 'IZLE': 91}; müdahale: İçmeler İtfaiye Müdürlüğü 10.9 km / 20.36 dk |
| dinamik_ruzgar_donusu | 1919 | tahliye önce {'ACIL': 1, 'HAZIRLIK': 11, 'IZLE': 84} → rüzgar dönünce {'ACIL': 5, 'HAZIRLIK': 3, 'IZLE': 11} |

Tüm senaryolar deterministik; `python senaryolar.py` aynı sonuçları üretir (`veri/senaryolar/ozet.md`).
