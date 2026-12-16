# AteşKes (EERIS+)

Orman yangını **risk tahmini**, **yayılım**, **tahliye önceliklendirmesi** ve **eğime/yangına duyarlı rota** sistemi.
Biz Teknopark İstanbul Ön Kuluçka Programı · Ekip: Esma (backend, veri çekme), Sultan (veri işleme, model, rota), Sudenur (CBS, frontend).

## Klasörler

| Klasör | İçerik |
|---|---|
| `backend/` | FastAPI v1 (Esma): veri hattı (FIRMS → yükseklik → hava → risk), bölgeler, yollar, kritik alanlar, model servisleri, dinamik rota izleme; Sultan'ın rota/tahliye uçları (`rota_api.py`) |
| `frontend/` | Leaflet tabanlı harita arayüzü |
| `data-processing/` | Risk modeli, FWI, yayılım, A* rota motoru, tahliye, pilot veri ve senaryolar |

## Hızlı başlangıç

```bash
python -m venv venv && venv\Scripts\activate          # Windows (macOS/Linux: source venv/bin/activate)
pip install -r backend/requirements-dev.txt           # yalnızca backend; tam veri/model hattı için: requirements.txt
copy .env.example backend\.env                        # MAP_KEY= satırına NASA FIRMS anahtarını yazın
cd backend
python pipeline.py --limit 60                         # veriyi çek (FIRMS → yükseklik → hava → risk → DB)
uvicorn main:app --reload                             # http://127.0.0.1:8000/docs
```

| Komut (`backend/` içinde) | Ne yapar |
|---|---|
| `python -m pytest` | Backend testleri (dış servis gerekmez, sahte HTTP ile) |
| `python smoke_test.py --url http://127.0.0.1:8000 --origin http://localhost:5500` | Çalışan sunucuya 26 uçtan uca kontrol (deploy sonrası canlı adresle de çalıştırın) |
| `python performans_olc.py` | `PERFORMANS_RAPORU.md` üretir |
| `python api_sozlesmesi.py` | v1 sözleşmesinin bozulmadığını denetler |

MAP_KEY yoksa API yine çalışır: `/bolgeler` 2021 Marmaris arşiv örneğini **`kaynak_durumu: "ornek_veri"`** etiketiyle döner.

Veri ve model hattının tamamı (veri seti, kalite raporu, model eğitimi, senaryolar, doğrulama, testler):

```bash
cd data-processing && python calistir.py
```

## Deployment (Render)

1. Repoyu GitHub'a gönderin. Render → **New + → Blueprint** → repoyu seçin (`render.yaml` okunur, Docker ile kurulur).
2. Ortam değişkenleri: `MAP_KEY` (panelde elle), `CORS_KOKENLERI` = frontend adresi. `YONETICI_ANAHTARI` otomatik üretilir.
3. Health check `/saglik`. Kurulunca: `python backend/smoke_test.py --url https://<servis>.onrender.com`.
4. Frontend `frontend/config.js` içindeki `BACKEND_URL` canlı adrese çevrilir.

Railway için `Procfile`, herhangi bir sunucu için `Dockerfile` hazırdır. Ücretsiz planda disk kalıcı değildir: DB her
başlatmada boş kurulur ve ilk `/bolgeler` isteği veri hattını çalıştırır.

## Veri akışı

```mermaid
flowchart LR
  FIRMS["NASA FIRMS<br/>VIIRS NOAA-21/20"] --> P
  OM["Open-Meteo<br/>(toplu)"] --> P
  DEM["Pilot DEM → Open-Topo-Data<br/>→ Open-Elevation"] --> P
  OSM["Overpass / OSM<br/>(yedek: pilot kopya)"] --> P
  P["pipeline.py<br/>(Esma)"] -->|Sultan'ın formülleri<br/>hesaplamalar.py| DB[(SQLite<br/>bolgeler, önbellekler,<br/>model sonuçları)]
  DB --> API["FastAPI /v1<br/>(main, yol_api, model_api)"]
  M["data-processing<br/>risk modeli, A*, tahliye,<br/>yayılım (Sultan)"] --> API
  API --> FE["Frontend Leaflet<br/>(Sudenur)"]
```

## Belgeler

- API (v1): [`API_DOKUMANTASYON.md`](API_DOKUMANTASYON.md) · canlı: `/docs`
- Esma'nın 6 aylık raporu ve performans: [`backend/ESMA_RAPOR.md`](backend/ESMA_RAPOR.md) · [`backend/PERFORMANS_RAPORU.md`](backend/PERFORMANS_RAPORU.md)
- Değişiklik günlüğü: [`CHANGELOG.md`](CHANGELOG.md)
- Veri standardı (koordinat, birim, boş değer kuralları): [`data-processing/VERI_STANDARDI.md`](data-processing/VERI_STANDARDI.md)
- Risk modeli kartı: [`data-processing/MODEL_KARTI.md`](data-processing/MODEL_KARTI.md)
- Raporlar: [Ay 2-3](data-processing/AY2_AY3_RAPOR.md) · [Ay 4-5](data-processing/AY4_AY5_RAPOR.md) · [Ay 6 final doğrulama](data-processing/AY6_RAPOR.md)
- Sunum notları (model ve rota): [`data-processing/SUNUM_NOTLARI.md`](data-processing/SUNUM_NOTLARI.md)

## Veri kaynakları

NASA FIRMS (VIIRS NOAA-20/21) · Open-Meteo (ERA5 ve tahmin) · Open-Topo-Data / AWS Terrain Tiles (SRTM) · ESA WorldCover 2021 · OpenStreetMap
