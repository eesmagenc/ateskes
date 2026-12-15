# Veri kalitesi raporu

## Model veri seti (veri/model/veri_seti.csv.gz)

229,483 satır × 35 sütun — **0 hata**, 0 uyarı/bilgi

Tüm kontroller geçti.

**Yıllara göre yeni yangın sayısı**

| Yıl | Satır | Yeni yangın | Oran |
|---|---|---|---|
| 2019 | 38,261 | 52 | %0.136 |
| 2020 | 38,265 | 46 | %0.120 |
| 2021 | 38,169 | 55 | %0.144 |
| 2022 | 38,263 | 35 | %0.091 |
| 2023 | 38,269 | 22 | %0.057 |
| 2024 | 38,256 | 46 | %0.120 |

**Özellik özetleri**

| Özellik | Ort. | Min | Maks |
|---|---|---|---|
| `sicaklik_maks` | 28.27 | 7.7 | 47.5 |
| `nem_min` | 32.31 | 5.0 | 92.0 |
| `ruzgar_ort` | 8.56 | 1.9 | 44.3 |
| `ruzgar_maks` | 15.43 | 4.0 | 60.7 |
| `yagis` | 0.73 | 0.0 | 94.4 |
| `yagissiz_gun` | 17.76 | 0.0 | 193.0 |
| `ffmc` | 90.34 | 21.95 | 100.31 |
| `dmc` | 171.12 | 1.78 | 936.52 |
| `dc` | 651.09 | 3.93 | 1693.18 |
| `isi` | 10.38 | 0.0 | 51.32 |
| `bui` | 196.88 | 1.81 | 924.25 |
| `fwi` | 34.6 | 0.0 | 107.13 |
| `yukseklik_ort` | 617.6 | 2.3 | 1756.6 |
| `egim_ort` | 10.42 | 0.64 | 21.0 |
| `egim_p90` | 20.4 | 1.1 | 46.32 |
| `oran_agac` | 0.59 | 0.01 | 0.95 |
| `oran_maki` | 0.05 | 0.0 | 0.28 |
| `oran_cayir` | 0.14 | 0.01 | 0.7 |
| `oran_tarim` | 0.1 | 0.0 | 0.94 |
| `oran_yerlesim` | 0.01 | 0.0 | 0.14 |
| `yakit_ort` | 0.77 | 0.26 | 0.99 |
| `yil_gunu_sin` | -0.31 | -1.0 | 0.87 |
| `yil_gunu_cos` | -0.55 | -1.0 | 0.51 |

## FIRMS VIIRS tespitleri (Muğla bbox)

5,208 satır × 15 sütun — **0 hata**, 3 uyarı/bilgi

| Kontrol | Sütun | Seviye | Adet | Açıklama |
|---|---|---|---|---|
| sabit | `satellite` | uyari | 5208 | tek değerli sütun (özellik olarak bilgi taşımaz) |
| sabit | `instrument` | uyari | 5208 | tek değerli sütun (özellik olarak bilgi taşımaz) |
| sabit | `version` | uyari | 5208 | tek değerli sütun (özellik olarak bilgi taşımaz) |

Tespit tipi dağılımı (0=bitki örtüsü, 2=statik kaynak, 3=açık deniz): {0: 5184, 3: 24}
Güven dağılımı (l/n/h): {'n': 4384, 'h': 474, 'l': 350} — modelde yalnızca type=0 ve n/h kullanılır.

## Backend SQLite `bolgeler` tablosu

0 satır × 15 sütun — **0 hata**, 0 uyarı/bilgi

Tüm kontroller geçti.
