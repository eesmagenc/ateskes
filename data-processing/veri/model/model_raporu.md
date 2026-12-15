# Risk modeli v1 — değerlendirme raporu

Oluşturma: 2026-12-15T06:47:37+00:00  ·  Seçilen model: **hgb** (doğrulama PR-AUC'sine göre)

## Veri

- 229,483 hücre-gün, 256 yeni yangın (taban oran %0.112)
- Geliştirme 2019-2023 (ileri-zincirli yıllık doğrulama, katlar [2020, 2021, 2022, 2023]) · test 2024
- 208 kara hücresi (0.1°), Mayıs-Ekim

## Test yılı (2024) sonuçları

| Yaklaşım | ROC-AUC | PR-AUC | Brier | Recall@%10 | Precision@%10 | Lift@%10 |
|---|---|---|---|---|---|---|
| kural_v2 | 0.581 | 0.0020 | — | 0.17 | 0.0021 | 1.7× |
| fwi | 0.671 | 0.0040 | — | 0.33 | 0.0039 | 3.3× |
| lojistik | 0.702 | 0.0081 | 0.001200 | 0.35 | 0.0042 | 3.5× |
| hgb | 0.742 | 0.0062 | 0.001200 | 0.37 | 0.0044 | 3.7× |

Taban oran (test): %0.120. PR-AUC rastgele tahminde taban orana eşittir; kural/FWI satırları olasılık değil skor olduğu için Brier verilmez.

Karşılaştırma: her güne taban oranı veren sabit tahminin Brier'i 0.001201.

## Doğrulama (ileri-zincirli, katlar [2020, 2021, 2022, 2023] birleşik)

| Yaklaşım | ROC-AUC | PR-AUC | Recall@%10 | Lift@%10 |
|---|---|---|---|---|
| kural_v2 | 0.615 | 0.0029 | 0.26 | 2.6× |
| fwi | 0.667 | 0.0027 | 0.28 | 2.8× |
| lojistik | 0.734 | 0.0034 | 0.34 | 3.4× |
| hgb | 0.755 | 0.0039 | 0.39 | 3.9× |

## En etkili özellikler (permütasyon önemi, son doğrulama yılında PR-AUC düşüşü)

1. `dc` — +0.0236
2. `yukseklik_ort` — +0.0159
3. `nem_min` — +0.0114
4. `isi` — +0.0092
5. `fwi` — +0.0092
6. `oran_yerlesim` — +0.0077
7. `yil_gunu_sin` — +0.0068
8. `yil_gunu_cos` — +0.0057

## Kalibrasyon (test yılı, 5 kova)

| Kova | Ort. tahmin | Gerçek oran | n |
|---|---|---|---|
| 0 | 0.0003 | 0.0005 | 7652 |
| 1 | 0.0004 | 0.0004 | 7651 |
| 2 | 0.0005 | 0.0006 | 7651 |
| 3 | 0.0009 | 0.0010 | 7651 |
| 4 | 0.0035 | 0.0034 | 7651 |

## Hata analizi (en riskli %10'a alarm verildiğinde)

Alarm eşiği: olasılık ≥ 0.00221

| Grup | n | Ort. FWI | Ort. nem | Ağaç+maki | Yerleşim | Tarım | Aylar |
|---|---|---|---|---|---|---|---|
| Doğru alarm | 17 | 58.5 | 19.1 | 0.523 | 0.024 | 0.201 | {6: 2, 8: 7, 10: 8} |
| Yanlış alarm | 3810 | 51.6 | 24.2 | 0.507 | 0.027 | 0.197 | {5: 186, 6: 773, 7: 643, 8: 551, 9: 199, 10: 1458} |
| Kaçan yangın | 29 | 44.4 | 25.6 | 0.626 | 0.015 | 0.134 | {5: 1, 6: 4, 7: 2, 8: 10, 9: 6, 10: 6} |

## Sınırlamalar

- Etiket uydu tespitidir: küçük/kısa yangınlar ve bulut altı kaçabilir; tarımsal anız yakma da 'yangın' görünür.
- Hava verisi ERA5 (~25 km): vadi/yamaç ölçeğindeki rüzgarı ve nemi göremez.
- İnsan kaynaklı tutuşma (yol, yerleşim yakınlığı, piknik alanı) özelliklerde yok; yanlış alarmların büyük kısmı
  'hava çok riskli ama kimse yakmadı' günleridir — bu modelin değil problemin doğası.
- Arazi örtüsü 2021 haritasıdır; 2021 büyük yangınlarından sonra yanmış alanlar 'ağaç' görünmeye devam edebilir.
- Model Muğla Mayıs-Ekim için doğrulandı; başka il/mevsimde kural tabanlı skora düşülmesi önerilir (risk_modeli.py bunu yapar).
