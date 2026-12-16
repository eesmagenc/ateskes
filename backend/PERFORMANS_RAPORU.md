# AteşKes — Backend Performans Raporu (Esma)

Üretim: `python performans_olc.py --tekrar 10` · 2026-12-16 16:33 · Python 3.14.4 · Windows AMD64

Ölçüm süreç içi (TestClient) yapıldı: ağ gecikmesi yok, dış servisler taklit edildi. Canlı ortamda dış servis süreleri `/v1/metrikler` → `dis_servisler` altında görülür.

## 1. Endpoint süreleri

`ilk` = soğuk çağrı (pilot graf/model yükleme dahil; canlıda başlangıçtaki ısıtma bunu karşılar). p50/p95 ilk çağrı hariç.

| Endpoint | Durum | İlk (ms) | p50 (ms) | p95 (ms) | Maks (ms) |
|---|---|---|---|---|---|
| GET /v1/saglik | 200 | 10.8 | 5.7 | 10.8 | 10.8 |
| GET /v1/bolgeler (DB'den, taze) | 200 | 15.4 | 7.7 | 15.4 | 15.4 |
| GET /v1/yollar (pilot) | 200 | 453.9 | 26.1 | 453.9 | 453.9 |
| GET /v1/yol-agi (geojson, tüm pilot) | 200 | 195.6 | 236.6 | 270.7 | 270.7 |
| GET /v1/kritik-alanlar | 200 | 8.7 | 8.2 | 8.9 | 8.9 |
| GET /v1/rota (yuksek_risk) | 200 | 144.2 | 64.7 | 144.2 | 144.2 |
| GET /v1/tahliye (yuksek_risk) | 200 | 380.9 | 275.2 | 380.9 | 380.9 |
| GET /v1/mudahale (yuksek_risk) | 200 | 309.0 | 309.3 | 316.6 | 316.6 |
| GET /v1/tehdit-izgarasi | 200 | 32.3 | 18.3 | 32.3 | 32.3 |
| POST /v1/model/risk (kural/model) | 200 | 2151.1 | 14.2 | 2151.1 | 2151.1 |
| POST /v1/model/yayilim | 200 | 16.2 | 14.1 | 16.2 | 16.2 |
| POST /v1/rota/izle | 201 | 58.2 | 58.2 | 72.4 | 72.4 |

**Dinamik rota (Hafta 16):** tehdit değişince yeniden değerlendirme 131.0 ms (sonuç: `gecerli`); tehdit değişmemişse 7.7 ms (hesap yapılmaz).

## 2. Dış servis çağrı sayısı — `/bolgeler`, 20 yeni yangın noktası (Hafta 18 optimizasyonu)

| | FIRMS | Open-Meteo | Yükseklik | Toplam istek |
|---|---|---|---|---|
| Ay 1 (nokta başına istek) | 1 | 20 | 20 | **41** (≥ 20 sn) |
| Şimdi, ilk çalıştırma | 2 | 1 | 1 | **4** |
| Şimdi, tekrar (yükseklik önbellekte) | 2 | 1 | 0 | **3** |

Not: Open-Topo-Data genel API'si 1 istek/sn → 20 yükseklik isteği ≥ 20 sn. Toplu istek: Open-Meteo 50 nokta/istek, Open-Topo-Data 20 nokta (100 konum)/istek. Ayrıca `/bolgeler` artık her çağrıda dış servise gitmiyor; 30 dakikada bir (BOLGE_TAZELIK_DK) hat çalışıyor, aradaki istekler DB'den okunuyor.

## 3. DEM ölçümü (Ay 2 · Hafta 7)

| Ölçüt | Değer |
|---|---|
| Dosya | data-processing/veri/pilot_marmaris/dem.npz |
| Dosya boyutu (KB, sıkıştırılmış) | 289.1 |
| Raster boyutu | 441 × 406 |
| Piksel boyu (m) | 30.6 |
| Karo zoom seviyesi | 12 |
| Kapsam (bbox) | [36.7892, 28.1693, 36.9008, 28.3207] |
| Yaklaşık alan (km²) | 167.4 |
| Bellekte (MB) | 0.72 |
| Yükleme (ms) | 5.3 |
| 1000 noktada yükseklik (ms) | 3.8 |
| Eğim türevlerinin ilk hesabı (ms) | 11.9 |
| 1000 noktada eğim (ms) | 2.6 |
| 200 merkez × 5 nokta (backend yolu, ms) | 4.2 |
| Nokta API'siyle karşılaştırma | Open-Topo-Data genel API: 100 konum/istek, 1 istek/sn, 1000 istek/gün → 200 merkez (1000 konum) ≥ 10 sn ve günlük kotanın tamamı |

**Sonuç:** pilot bölge için raster DEM, nokta API'sinden birkaç bin kat hızlı ve kota tüketmiyor. Pilot dışı noktalar için Open-Topo-Data (toplu) + kalıcı önbellek yeterli. İl ölçeğine çıkılırsa il başına bir DEM kopyası önerilir (`data-processing/dem.py`): ölçülen yoğunluk 1.7 KB/km² → Muğla ili (~12.650 km²) ≈ 21 MB sıkıştırılmış, bellekte ≈ 54 MB.
