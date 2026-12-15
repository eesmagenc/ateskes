# AteşKes — Ay 2-3 Raporu (Veri İşleme & Model · Sultan)

Plan: *6 Aylık Aksiyon Planı*, Hafta 5-12. Bu rapor Ay 4-5 çalışmasından (`AY4_AY5_RAPOR.md`) **sonra**
yazıldı; eksik kalan Ay 2-3 işleri tamamlanıp rota/tahliye motoruna geri bağlandı.

## 1. Özet — hafta hafta ne teslim edildi

| Hafta | Plan maddesi | Teslim | Dosya |
|---|---|---|---|
| 5 | Veri standardı, uydu değişkeni seçimi | Koordinat/zaman/birim/null kuralları, kaynak gerekçeleri | `VERI_STANDARDI.md` |
| 6 | Veri kalitesi kontrolleri | Eksik, aralık, tekrar, geometri (geopandas), zaman kontrolleri + rapor | `veri_kalitesi.py`, `veri/model/veri_kalitesi_raporu.md` |
| 7 | Eğim yöntemi doğrulama | 3 yöntem × 400 nokta, MAE/korelasyon, birim kararı | `egim_karsilastirma.py`, `veri/model/egim_karsilastirma.md` |
| 8 | Eğitim veri seti | Muğla 2019-2024, hücre-gün tablosu, zamansal bölme | `veri_seti.py`, `veri/model/veri_seti.csv.gz` |
| 9 | Özellik mühendisliği | Kanada FWI sistemi (standart test vektörüyle doğrulandı), arazi örtüsü, mevsimsellik | `fwi.py`, `arazi_ortusu.py` |
| 10 | Belirsizlik | Erken/orta/geç varış senaryosu, kötü durum güvenlik payı, tahmini çevre bandı | `yayilim.py`, `tahliye.py` |
| 11 | Metrikler, kalibrasyon | ROC-AUC, PR-AUC, Brier, Recall/Precision@%10, isotonic kalibrasyon, hata analizi | `model_egitimi.py`, `veri/model/model_raporu.md` |
| 12 | Model v1 + servis | joblib + JSON kart, kural tabanlı yedekli servis, 3 endpoint | `risk_modeli.py`, `modeller/`, `backend/rota_api.py` |

Testler: `pytest tests/` → **45/45** geçiyor (14 yeni test: FWI test vektörü, arazi örtüsü, kalite kontrolleri, eğim, metrik, servis yedeği).

## 2. Eğim karşılaştırması (Hafta 7)

400 rastgele kara noktası (Marmaris DEM). Referans: 200 m × 200 m pencerede düzlem uydurma.

| Yöntem | MAE (°) | Yanlılık (°) | Korelasyon |
|---|---|---|---|
| Eski 5 nokta (max fark) | 2.44 | +0.71 | 0.910 |
| **Yeni 5 nokta (merkezi fark + cos enlem)** | **0.82** | +0.31 | **0.992** |
| Raster 30 m | 1.79 | +1.09 | 0.971 |

Yeni formül hatayı **3 kat** azalttı. Raster 30 m'nin "hatası" ölçek farkıdır (daha küçük engebeyi görür).
Karar: eğim her yerde **derece**; yüzde yalnızca rota motorunda araç sınırları için.

## 3. Arazi örtüsü → yakıt (Hafta 9)

ESA WorldCover 2021 (10 m) pencereli okunuyor; sınıf → yakıt çarpanı (ağaç/maki 1.0, çayır 0.7, tarım 0.35,
yerleşim 0.1, su 0). Marmaris pilotu: %64 ağaç, %9 maki, %18 su, %5.5 yerleşim.

Etkisi (yüksek risk senaryosu): ACİL/HAZIRLIK/İZLE **3/121/31 → 1/11/84**. Önceki model denize ve
yerleşime de yangın yayıyordu; yakıt eklenince tehdit gerçekçi olarak ormanlık koridorlarla sınırlandı.

**Bulgu — istasyon değişimi:** arazi örtüsüyle müdahale istasyonu Armutalan (5 km, 12 dk) yerine İçmeler
(16.8 km, 27 dk) seçildi. Sebep: Armutalan'ın kısa yolu tehdit altındaki ormandan geçiyor (maliyet 64.9);
güvenli alternatifi 24 km (58.6). Bu bir hata değil, `w_tehdit` ağırlığının politika tercihidir — AFAD/itfaiye
ile birlikte kalibre edilmesi gereken bir parametre (duyarlılık analizinde `w_tehdit=12` aynı geçişi zaten gösteriyordu).

## 4. FWI (Hafta 9)

Van Wagner (1987) denklemleri. Standart test dizisinin 1. günü (T=17, RH=42, W=25, P=0, Nisan)
FFMC 87.7 / DMC 8.5 / DC 19.0 / ISI 10.9 / BUI 8.5 / FWI 10.1 — yayımlanmış referansla **birebir**.
FWI 1 Mart'tan itibaren zincirleme hesaplanır (DC ~2 ay hafızalıdır).

## 5. Risk modeli v1 (Hafta 8, 11, 12)

**Veri seti (Hafta 8):** Muğla ve çevresi (36.55-37.60 K, 27.20-29.45 D), 0.1° hücre (~10 km), **208 kara hücresi**,
2019-2024 Mayıs-Ekim → **229.483 hücre-gün**. Etiket: o gün hücrede VIIRS 375 m ile **yeni** bitki örtüsü yangını
(önceki 3 günde aynı/komşu hücrede tespit yok). Süren yangınların sonraki günleri (149 satır) veri setinden çıkarıldı —
model "yangın çıkma" riskini öğrenir, "yangın sürüyor"u değil. **256 yeni yangın**, taban oran %0.11.
Kalite raporu: 0 hata (eksik, aralık, tekrar, geometri, zaman kontrolleri).

**Özellikler (23):** günlük hava (T maks, RH min, rüzgar ort/maks, yağış, yağışsız gün), FWI'nın 6 bileşeni,
hücre arazisi (yükseklik, eğim ort/p90, ağaç/maki/çayır/tarım/yerleşim oranı, yakıt), mevsimsellik (sin/cos).
Listesi ve birimleri `modeller/risk_model_v1.json` ve `veri_seti.OZELLIKLER`'de.

**Sızıntı önlemi:** rastgele bölme yok. 2024 **test yılı** en sona kadar hiç kullanılmadı. Model seçimi ve kalibrasyon
**ileri-zincirli yıllık doğrulama** ile: 2020, 2021, 2022, 2023 her biri yalnızca kendinden önceki yıllarla eğitilen
modelle tahmin edildi (toplam 158 doğrulama yangını). Tek doğrulama yılı (2023) yalnızca 22 yangın içerdiği için
güvenilmezdi — ilk denemede bu yüzden yanlış model seçiliyordu.

**Sonuçlar — test yılı 2024 (46 yangın, 38.256 hücre-gün):**

| Yaklaşım | ROC-AUC | Recall@%10 | Lift@%10 |
|---|---|---|---|
| Kural tabanlı skor (eski `risk_skoru`) | 0.581 | 0.17 | 1.7× |
| FWI tek başına | 0.671 | 0.33 | 3.3× |
| Lojistik regresyon | 0.702 | 0.35 | 3.5× |
| **HistGradientBoosting, monoton kısıtlı (model_v1)** | **0.731** | **0.43** | **4.3×** |

Doğrulamada da sıralama aynı (HGB 0.758 / 3.9×, lojistik 0.734, FWI 0.667, kural 0.615).
Ay 6'da modele **monoton kısıt** eklendi (sıcaklık/rüzgar/kuraklık arttıkça risk azalamaz, nem/yağış arttıkça artamaz):
kısıtsız model az örnekle ters ilişkiler öğreniyordu; kısıt doğrulama PR-AUC'sini de iyileştirdi (bkz. `dogrulama.py`).

Okuma: alarm bütçesi "en riskli %10 hücre-gün" olursa model **yangınların %43'ünü** yakalıyor; rastgele seçim %10
yakalardı. Eski kural tabanlı skor rastgeleden ancak biraz iyi — **ağırlıklarının elle seçildiği bu skorun yerine
veriyle doğrulanmış bir modelin gelmesi bu ayın ana çıktısı**. FWI tek başına güçlü bir taban; model ondan
anlamlı ama mütevazı biçimde daha iyi.

**Kalibrasyon:** test yılında 5 kovada tahmin edilen ve gerçekleşen oranlar örtüşüyor (ör. en üst kova
%0.35 tahmin / %0.34 gerçek). Bu yüzden arayüzde "taban riskin X katı" (`goreli_risk`) güvenle gösterilebilir.

**En etkili özellikler:** mevsim, yükseklik, DC (kuraklık kodu, ~2 aylık birikim), tarım oranı, minimum nem,
rüzgar, FWI. Yani anlık sıcaklıktan çok **birikmiş kuraklık** belirleyici — FWI'yı eklemenin gerekçesi bu.

**Hata analizi:** yanlış alarmların büyük kısmı Haziran-Ağustos ve Ekim'de, FWI'nın zaten yüksek olduğu günler:
"hava çok riskli ama tutuşturan olmadı". Kaçan yangınlar daha ormanlık (ağaç+maki %63) ve FWI'sı daha düşük
(44 vs 59) hücrelerde — insan kaynaklı/kısa süreli tutuşmalar. v2 için en değerli ek: yol/yerleşime yakınlık.

**Somut kontrol:** 3 Ağustos 2021 (Muğla yangın haftası) için bölge ortalaması taban riskin **4.6 katı**,
10 Mayıs 2024 için **0.3 katı**.

**Servis (Hafta 12):** `risk_modeli.py` canlı tahminde Open-Meteo'dan son 92 günü çekip FWI zincirini kurar.
Model dosyası yoksa, nokta Muğla dışındaysa, mevsim Mayıs-Ekim dışındaysa ya da hava servisi yanıt vermezse
**kural tabanlı skora düşer** ve yanıtta `yontem` + `neden` alanlarıyla bunu açıkça söyler.

Tam rapor: `veri/model/model_raporu.md` · Model kartı: `modeller/risk_model_v1.json`.

## 6. Belirsizlik (Hafta 10)

- Yayılma hızına ±%35 belirsizlik bandı: her kritik alan için **erken / orta / geç** varış süresi.
- Tahliye durumu kötü senaryoya göre de kontrol edilir: İZLE olarak görünen alan, kötü durumda güvenlik payı
  60 dk'nın altına düşüyorsa HAZIRLIK'a yükseltilir. Tabloda `guvenlik_payi_kotu_dk` sütunu.
- Haritada `tahmini_cevre_kotu` katmanı: aynı süre içindeki en kötü durum çevresi.
- Model tarafında: isotonic kalibrasyon sayesinde olasılık "%x" olarak okunabilir (kalibrasyon tablosu raporda).

## 7. Sınırlılıklar

- Etiket uydu tespiti (VIIRS 375 m, günde ~2 geçiş): küçük/kısa yangınlar ve anız yakma ayrımı yok.
- ERA5 ~25 km: yamaç/vadi ölçeğindeki rüzgar görünmez. Canlıda Open-Meteo tahmini de aynı ölçekte.
- İnsan faktörü (yola/yerleşime yakınlık, tatil yoğunluğu) özelliklerde yok → v2 adayı.
- WorldCover 2021: 2021 Ağustos yangınlarından sonra yanan alanlar hâlâ "ağaç". v2'de Sentinel-2 NBR/NDVI ile düzeltilmeli.
- Model yalnızca Muğla ve Mayıs-Ekim için doğrulandı. Kapsam dışında servis otomatik olarak kural tabanlı skora düşer ve bunu `yontem` alanında söyler.

## 8. Çalıştırma

```bash
cd data-processing
python veri_seti.py          # ilk sefer ~10-20 dk (FIRMS + Open-Meteo + DEM + WorldCover), sonra önbellekten
python model_egitimi.py      # modeller/risk_model_v1.joblib + .json, veri/model/model_raporu.md
python veri_kalitesi.py      # veri/model/veri_kalitesi_raporu.md
python egim_karsilastirma.py # veri/model/egim_karsilastirma.md
pytest tests/
```

Yeni endpoint'ler: `GET /risk?lat=&lon=` · `GET /risk-haritasi?gun=0|1` · `GET /model-karti`.
