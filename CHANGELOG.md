# Değişiklik günlüğü

## [1.0.0] — 2026-12-16 · Backend v1 (Esma, Ay 2-6)

### Eklendi
- Veri hattı `backend/pipeline.py`: FIRMS → yükseklik/eğim → Open-Meteo (toplu) → kritik alanlar → risk → SQLite; adım adım kayıt, kilit, kısmi başarı.
- Kaynak modülleri `backend/kaynaklar/` (firms, meteo, yukseklik, osm) ve ortak HTTP istemcisi (yeniden deneme, Retry-After, hız sınırı, ham yanıt arşivi).
- FIRMS: iki VIIRS uydusu (NOAA-21 + NOAA-20), tekrar tespitlerin ~400 m içinde birleştirilmesi.
- Yükseklik: pilot DEM → Open-Topo-Data (toplu) → Open-Elevation; kalıcı önbellek.
- `/v1` ön eki, standart hata gövdesi, `X-Istek-Id`, `meta` alanı, `/saglik`, `/saglik/kaynaklar`, `/surum`, `/metrikler`, `/pipeline/*`.
- Model servisleri `POST /v1/model/risk`, `POST /v1/model/yayilim`, `GET /v1/model/gecmis`.
- `/v1/yol-agi`, `/v1/kritik-alanlar`, dinamik rota izleme `/v1/rota/izle`.
- Sultan'ın rota uçlarına doğrulama, hata kodları, `tehdit_surumu`, dinamik senaryo ve canlı tehdit önbelleği.
- Testler (67 adet), smoke test, performans raporu, dondurulmuş API sözleşmesi, Dockerfile / render.yaml / Procfile, `.env.example`.

### Değişti
- FIRMS varsayılanı MODIS_NRT → VIIRS (Sultan'ın veri standardı). S-NPP NRT verisi 02.11.2026'da kesildiği için NOAA-21/20.
- `/bolgeler` artık DB'den okur; dış servislere 30 dakikada bir gidilir. 20 nokta için 41 dış istek → 3-4.
- Kök `requirements.txt` UTF-16'dan UTF-8'e çevrildi (pip/Docker uyumu).

### Kaldırıldı
- `GET /debug-firms` (MAP_KEY'i yanıtta gösteriyordu).
- Gerçek DB'ye yazan modül düzeyi `backend/test_veritabani.py` betiği (pytest testine çevrildi).

## [0.1.0] — Ay 1
- İlk FastAPI uygulaması: `/bolgeler`, `/yollar`, `/istatistikler`.
