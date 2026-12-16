# Model Kartı — `risk_model_v1` (Ay 6 · Hafta 21)

Sorumlu: Sultan · Dosyalar: `modeller/risk_model_v1.joblib` (45 KB), `modeller/risk_model_v1.json` (makine okunur kart)
Yeniden üretme: `python calistir.py` (veya yalnızca model: `python model_egitimi.py`, ~10 sn)

## Ne tahmin ediyor?

**Muğla'daki ~10 km × 10 km'lik bir hücrede belirli bir günde yeni bir orman/bitki örtüsü yangınının başlama olasılığı.**
Yangının nereye ve ne hızla yayılacağı bu modelin değil, `yayilim.py`'nin işidir. Rota ve tahliye `rota.py` ve `tahliye.py` ile hesaplanır.

## Sürüm kaydı

| Alan | Değer |
|---|---|
| Algoritma | scikit-learn `HistGradientBoostingClassifier` (8 yaprak, min 500 örnek/yaprak, L2=2, **monoton kısıtlı**) |
| Kalibrasyon | Platt (sigmoid), ileri-zincirli doğrulamanın katman-dışı tahminleriyle |
| Eğitim verisi | `veri/model/veri_seti.csv.gz`, sha256 `9c1e5d061ee85e96…`, 229.483 satır |
| Eğitim yılları | 2019-2023 (Mayıs-Ekim), 210 yeni yangın |
| Test yılı | 2024 (46 yangın). Model seçiminde **hiç kullanılmadı** |
| Kapsam | Muğla ve çevresi `36.55-37.60 K, 27.20-29.45 D`, 208 kara hücresi (0.1°), Mayıs-Ekim |
| Bağımlılıklar | scikit-learn 1.10, pandas 3.1, numpy 2.5, joblib 1.6 |

## Özellikler (23)

| Grup | Özellikler | Kaynak |
|---|---|---|
| Günlük hava | `sicaklik_maks`, `nem_min`, `ruzgar_ort`, `ruzgar_maks`, `yagis`, `yagissiz_gun` | Open-Meteo (ERA5) |
| Yangın hava indeksi | `ffmc`, `dmc`, `dc`, `isi`, `bui`, `fwi` | `fwi.py` (Kanada FWI, 1 Mart'tan zincirleme) |
| Arazi | `yukseklik_ort`, `egim_ort`, `egim_p90` | AWS Terrain Tiles (SRTM) |
| Bitki örtüsü | `oran_agac`, `oran_maki`, `oran_cayir`, `oran_tarim`, `oran_yerlesim`, `yakit_ort` | ESA WorldCover 2021 |
| Mevsim | `yil_gunu_sin`, `yil_gunu_cos` | tarih |

Birim ve aralıklar: `VERI_STANDARDI.md` ve `veri_seti.OZELLIKLER`.
Monoton kısıtlar: sıcaklık, rüzgar, yağışsız gün ve 6 FWI bileşeni **artırıcı**; nem ve yağış **azaltıcı**.

## Performans

| | ROC-AUC | Recall@%10 | Lift@%10 |
|---|---|---|---|
| Doğrulama (2020-2023, ileri-zincirli) | 0.758 | 0.39 | 3.9× |
| **Test (2024)** | **0.731** | **0.43** | **4.3×** |
| Karşılaştırma, test: kural tabanlı eski skor | 0.581 | 0.17 | 1.7× |
| Karşılaştırma, test: FWI tek başına | 0.671 | 0.33 | 3.3× |

Kalibrasyon: test yılında 5 kovada tahmin edilen ve gerçekleşen oranlar örtüşüyor (`veri/model/model_raporu.md`).
Hız: tek hücre ~3 ms, tüm bölge (208 hücre) ~3 ms; yükleme ~10 ms (`veri/model/dogrulama_raporu.md`).

## Güçlü yönler

- **Doğrulanmış:** zamansal bölme, test yılı en sona kadar görülmedi; rakamlar uydu tespitleriyle ölçüldü, varsayıma dayanmıyor.
- **Eski skordan belirgin iyi:** aynı alarm bütçesinde 2.5 kat daha fazla yangın yakalıyor.
- **Kalibre:** "taban riskin 4 katı" gibi ifadeler sayısal olarak doğru.
- **Fiziksel tutarlı:** monoton kısıt sayesinde "hava ısındı, risk düştü" gibi ters sonuç veremez.
- **Açıklanabilir:** riski hangi günlük koşulların yükselttiği ablasyonla gösterilebilir (`dogrulama.py`, bölüm 3).
- **Hafif ve dayanıklı:** 45 KB, milisaniyeler içinde çalışır. Kapsam dışında veya servis hatasında kural tabanlı skora düşer ve bunu söyler.

## Zayıf yönler ve sınırlılıklar

- **Mutlak olasılıklar küçük** (ortalama gün %0.1): yangın nadir bir olay. Arayüzde olasılık yerine göreli risk (kat) gösterilmeli.
- **Yanlış alarm çok:** en riskli %10'da isabet %0.5. Yüksek riskli günlerin çoğunda tutuşturan bir kaynak olmuyor; insan faktörü modelde yok.
- **Az örnek:** 5 yılda 210 yangın. Tek tek olaylarda sıralama değişken: Bördübet 2022 en riskli %14'te, Marmaris 2021 ise yalnızca 2 yıllık veriyle eğitilen modelde orta sıralarda.
- **Kaba hava çözünürlüğü:** ERA5 ~25 km, vadi rüzgarı ve yerel nem görülmüyor.
- **Etiket gürültüsü:** VIIRS 375 m küçük ve kısa yangınları, bulut altını kaçırabilir. Ekim'deki tespitlerin bir kısmı tarımsal yakma olabilir.
- **Eğitim ve canlı uydu farkı:** model etiketleri NASA FIRMS **VIIRS S-NPP** arşivinden üretildi. S-NPP'nin
  canlı (NRT) verisi 02.11.2026'da kesildiği için backend'in canlı yangın noktaları artık **NOAA-20 + NOAA-21**'den
  geliyor (aynı VIIRS 375 m cihazı). Bu, risk tahminini doğrudan etkilemez: model girdisi yalnızca hava, FWI ve arazidir,
  canlı yangın tespiti modele girmez. Etkisi karşılaştırmada görülür: iki uydu günde ~4 geçiş yaptığı için canlıda
  S-NPP'ye göre biraz daha fazla (özellikle küçük ve kısa) yangın görünebilir. Model çıktısı canlı tespitlerle
  doğrulanacaksa bu küçük fark hesaba katılmalı; yeniden eğitimde NOAA-20 arşivi (2018 sonrası) de kullanılabilir.
- **Statik arazi örtüsü:** 2021 WorldCover haritası kullanılıyor; 2021 sonrası yanan alanlar hâlâ "orman" görünüyor.
- **Kapsam:** yalnızca Muğla ve Mayıs-Ekim. Başka il için `veri_seti.BBOX` değiştirilip yeniden eğitilmeli.

## Kullanım

```python
from risk_modeli import risk_tahmini, risk_haritasi
risk_tahmini(37.03, 28.35)          # {"yontem": "model_v1" | "kural_v2", "goreli_risk", "seviye", "fwi", ...}
risk_haritasi(gun_ofseti=1)         # yarın için 208 hücre
```
API: `GET /risk`, `GET /risk-haritasi`, `GET /model-karti`.
