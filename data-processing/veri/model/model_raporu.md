# Risk modeli v1 — değerlendirme raporu

Oluşturma: 2026-12-15T13:16:03+00:00  ·  Seçilen model: **hgb** (doğrulama PR-AUC'sine göre)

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
| hgb | 0.731 | 0.0055 | 0.001200 | 0.43 | 0.0052 | 4.3× |

Taban oran (test): %0.120. PR-AUC rastgele tahminde taban orana eşittir; kural/FWI satırları olasılık değil skor olduğu için Brier verilmez.

Karşılaştırma: her güne taban oranı veren sabit tahminin Brier'i 0.001201.

## Doğrulama (ileri-zincirli, katlar [2020, 2021, 2022, 2023] birleşik)

| Yaklaşım | ROC-AUC | PR-AUC | Recall@%10 | Lift@%10 |
|---|---|---|---|---|
| kural_v2 | 0.615 | 0.0029 | 0.26 | 2.6× |
| fwi | 0.667 | 0.0027 | 0.28 | 2.8× |
| lojistik | 0.734 | 0.0034 | 0.34 | 3.4× |
| hgb | 0.758 | 0.0041 | 0.39 | 3.9× |

## En etkili özellikler (permütasyon önemi, son doğrulama yılında PR-AUC düşüşü)

1. `yil_gunu_cos` — +0.0218
2. `yukseklik_ort` — +0.0169
3. `dc` — +0.0150
4. `oran_tarim` — +0.0143
5. `nem_min` — +0.0139
6. `ruzgar_maks` — +0.0132
7. `ruzgar_ort` — +0.0126
8. `fwi` — +0.0121

## Kalibrasyon (test yılı, 5 kova)

| Kova | Ort. tahmin | Gerçek oran | n |
|---|---|---|---|
| 0 | 0.0002 | 0.0005 | 7652 |
| 1 | 0.0003 | 0.0005 | 7651 |
| 2 | 0.0005 | 0.0004 | 7651 |
| 3 | 0.0009 | 0.0013 | 7651 |
| 4 | 0.0038 | 0.0033 | 7651 |

## Hata analizi (en riskli %10'a alarm verildiğinde)

Alarm eşiği: olasılık ≥ 0.00229

| Grup | n | Ort. FWI | Ort. nem | Ağaç+maki | Yerleşim | Tarım | Aylar |
|---|---|---|---|---|---|---|---|
| Doğru alarm | 20 | 57.4 | 21.9 | 0.459 | 0.027 | 0.212 | {6: 4, 8: 7, 9: 1, 10: 8} |
| Yanlış alarm | 3806 | 52.4 | 23.5 | 0.516 | 0.027 | 0.19 | {5: 172, 6: 977, 7: 589, 8: 562, 9: 183, 10: 1323} |
| Kaçan yangın | 26 | 43.6 | 24.2 | 0.688 | 0.011 | 0.118 | {5: 1, 6: 2, 7: 2, 8: 10, 9: 5, 10: 6} |

## Sınırlamalar

- Etiket uydu tespitidir: küçük/kısa yangınlar ve bulut altı kaçabilir; tarımsal anız yakma da 'yangın' görünür.
- Hava verisi ERA5 (~25 km): vadi/yamaç ölçeğindeki rüzgarı ve nemi göremez.
- İnsan kaynaklı tutuşma (yol, yerleşim yakınlığı, piknik alanı) özelliklerde yok; yanlış alarmların büyük kısmı
  'hava çok riskli ama kimse yakmadı' günleridir — bu modelin değil problemin doğası.
- Arazi örtüsü 2021 haritasıdır; 2021 büyük yangınlarından sonra yanmış alanlar 'ağaç' görünmeye devam edebilir.
- Model Muğla Mayıs-Ekim için doğrulandı; başka il/mevsimde kural tabanlı skora düşülmesi önerilir (risk_modeli.py bunu yapar).
