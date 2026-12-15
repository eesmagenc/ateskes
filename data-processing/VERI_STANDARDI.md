# AteşKes Veri Standardı (Ay 2 · Hafta 5)

Sorumlu: Sultan (Veri İşleme & Model). Backend (Esma) ve CBS/arayüz (Sudenur) bu kurallara göre veri üretir ve okur.
`veri_kalitesi.py` bu belgedeki kuralları otomatik olarak denetler.

## 1. Koordinat ve geometri

| Kural | Değer |
|---|---|
| Koordinat sistemi | **EPSG:4326 (WGS84)**, ondalık derece |
| Sıra | API ve tablolarda `lat`, `lon` ayrı alanlar; **GeoJSON'da `[lon, lat]`** (standart gereği) |
| Hassasiyet | 5 ondalık (~1 m). Daha fazlası anlamsız, daha azı (3 ondalık ≈ 100 m) rota için yetersiz |
| Mesafe | metre; haversine (`hesaplamalar.haversine_mesafe`). Derece cinsinden mesafe **kullanılmaz** |
| Alan geometrisi | GeoJSON `Polygon`, dış halka saat yönünün tersine, kapalı (ilk = son nokta) |
| Çalışma alanı | Pilot: Marmaris `(36.79, 28.17, 36.90, 28.32)` · Model: Muğla ve çevresi `(36.55, 27.20, 37.60, 29.45)` |

## 2. Zaman

- Saklama: **UTC, ISO 8601** (`2026-08-14T11:30:00Z`). Tarih tek başına: `2026-08-14`.
- Gösterim: arayüz Europe/Istanbul (UTC+3) çevirir.
- Günlük hava verisi istisnadır: Open-Meteo `timezone=Europe/Istanbul` ile **yerel gün** olarak alınır (günlük maksimum sıcaklık yerel güne aittir).
- FIRMS `acq_date` + `acq_time` UTC'dir (`acq_time` = HHMM).

## 3. Birimler ve alan adları

| Alan | Birim | Aralık | Not |
|---|---|---|---|
| `sicaklik` / `sicaklik_maks` | °C | -30…50 | 2 m hava sıcaklığı |
| `nem` / `nem_min` | % | 0…100 | bağıl nem |
| `ruzgar_hizi` / `ruzgar_ort` / `ruzgar_maks` | **km/s** | 0…150 | 10 m. Open-Meteo varsayılanı km/s; m/s gelen veri ×3.6 |
| `ruzgar_yonu` | derece | 0…360 | **rüzgarın GELDİĞİ yön** (meteoroloji standardı). Yangın ters yöne (+180°) gider |
| `yagis` | mm/gün | 0…300 | |
| `yukseklik_metre` | m | -50…4200 | deniz seviyesinden |
| `egim_derece` | **derece** | 0…90 | Bkz. `veri/model/egim_karsilastirma.md`. Yüzde yalnızca rota motorunda: `%=100·tan(°)` |
| `egim_yonu` | 8 yön + `"duz"` | | `kuzey, kuzeydogu, dogu, …, kuzeybati`; eğim < 0.5° ise `"duz"` |
| `risk_skoru` | 0…1 | | kural tabanlı skor; model olasılığı ayrı alandır (`olasilik`) |
| `olasilik` | 0…1 | | kalibre model çıktısı (bir hücrede o gün yeni yangın olasılığı) |
| `goreli_risk` | kat | 0…∞ | `olasilik / taban_oran`; 1 = ortalama gün |
| `yayilma_hizi` | `"yavas" / "orta" / "hizli"` | | metin; sayısal hız `km/s` olarak ayrı alanda |
| `fwi`, `ffmc`, `dmc`, `dc`, `isi`, `bui` | indeks | | Kanada FWI sistemi; EFFIS sınıfları 5.2/11.2/21.3/38/50 |
| süreler | dakika (`_dk`) veya saat (`_saat`) | | alan adında birim son eki zorunlu |
| mesafeler | metre (`_m`) veya km (`_km`) | | aynı şekilde |

**Adlandırma:** Türkçe, küçük harf, `snake_case`, Türkçe karakter yok (`egim_yonu`, `guncelleme_zamani`). Birim belirsizse son ek: `_m`, `_km`, `_dk`, `_saat`, `_derece`, `_yuzde`.

## 4. Boş değer (null) politikası

| Durum | Kural |
|---|---|
| Ölçüm yok | `null` (JSON) / `NaN` (pandas). **0 ile doldurulmaz** — 0 °C ve 0 km/s gerçek değerlerdir |
| Zorunlu alanlar | `bolge_id`, `lat`, `lon`, `guncelleme_zamani` — biri yoksa satır yazılmaz |
| API hata verirse | alan `null`, yanıtta `"kaynak_hatasi": "<servis>"`; mock/sahte değer **üretilmez** (frontend sahte veriyi gerçek sanabiliyor) |
| Modelde | FWI zincirinde eksik gün: T=20 °C, RH=%50, rüzgar 10 km/s, yağış 0 varsayımı (zinciri koparmamak için) ve rapora yazılır |
| Kategorik | bilinmeyen = `"bilinmiyor"`, boş string kullanılmaz |

## 5. Veri kaynakları ve hangi uydu değişkeni neden

| İhtiyaç | Kaynak | Çözünürlük | Neden bu |
|---|---|---|---|
| Aktif yangın (etiket + canlı) | NASA FIRMS **VIIRS S-NPP / NOAA-20** (375 m) | günde ~2 geçiş | MODIS (1 km) küçük yangınları kaçırıyor; VIIRS 2012'den beri arşivli. Backend şu an `MODIS_NRT` kullanıyor → `VIIRS_SNPP_NRT`'ye geçilmesi önerilir |
| Yakıt / arazi örtüsü | **ESA WorldCover 2021** (10 m) | statik | Ücretsiz, global, orman/maki/tarım ayrımı var; Corine (100 m) Türkiye'de 2018'de kaldı |
| Bitki kuruluğu | Sentinel-2 **NDVI/NDMI** | 10-20 m, 5 gün | *Planlı (v2)*: yakıt nemini doğrudan ölçer; şimdilik FWI'nın DMC/DC kodları bunun yerine geçiyor |
| Yükseklik / eğim | AWS Terrain Tiles (SRTM 30 m) | statik | Open-Topo-Data ile 0-8 m fark doğrulandı; karo olarak toplu indirilebiliyor |
| Hava (geçmiş) | Open-Meteo Archive (ERA5, ~25 km) | günlük | Anahtarsız, çok noktalı istek destekli |
| Hava (canlı + tahmin) | Open-Meteo Forecast, `past_days=92` | günlük/saatlik | FWI zinciri için geçmiş 3 ay da aynı istekle gelir |
| Göktürk / ulusal uydu | — | — | Erişim kurumsal başvuru gerektiriyor; ön kuluçka kapsamında **kullanılmıyor**, ileride OGM işbirliğiyle değerlendirilecek |
| Yol ağı, kritik tesisler | OpenStreetMap (Overpass) | — | Pilot için anlık kopya repoda (`veri/pilot_marmaris/`). Canlı Overpass rate-limit'e takılabiliyor |

## 6. Dosya biçimleri

- Tablolar: CSV (UTF-8, virgül, başlık satırı), büyükse `.csv.gz`. Excel'e özel biçim yok.
- Raster: `.npz` (numpy) + yanında `meta` (bbox, zoom, piksel_m). Dağıtım gerekirse GeoTIFF.
- Harita katmanları: GeoJSON `FeatureCollection`, her feature'da `properties.katman` (frontend bu alana göre stil seçer).
- Model: `modeller/<ad>_v<N>.joblib` + aynı adla `.json` şema/metrik kartı.

## 7. Sürümleme

Veri seti ve model dosyalarının adı sürüm içerir (`risk_model_v1`). Özellik listesi değişirse sürüm artar; backend modeli `.json`'daki `ozellikler` listesine göre besler, sıra koddan değil o listeden alınır.
