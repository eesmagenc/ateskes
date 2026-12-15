# AteşKes (EERIS+)

Orman yangını **risk tahmini**, **yayılım**, **tahliye önceliklendirmesi** ve **eğime/yangına duyarlı rota** sistemi.
Biz Teknopark İstanbul Ön Kuluçka Programı · Ekip: Esma (backend, veri çekme), Sultan (veri işleme, model, rota), Sudenur (CBS, frontend).

## Klasörler

| Klasör | İçerik |
|---|---|
| `backend/` | FastAPI: `/bolgeler`, `/yollar`, `/istatistikler` (`main.py`) ve rota/tahliye/risk endpoint'leri (`rota_api.py`) |
| `frontend/` | Leaflet tabanlı harita arayüzü |
| `data-processing/` | Risk modeli, FWI, yayılım, A* rota motoru, tahliye, pilot veri ve senaryolar |

## Hızlı başlangıç

```bash
python -m venv venv && venv\Scripts\activate      # Windows
pip install -r requirements.txt
cd backend && uvicorn main:app --reload           # http://127.0.0.1:8000/docs
```

Veri ve model hattının tamamı (veri seti, kalite raporu, model eğitimi, senaryolar, doğrulama, testler):

```bash
cd data-processing && python calistir.py
```

## Belgeler

- API: [`API_DOKUMANTASYON.md`](API_DOKUMANTASYON.md)
- Veri standardı (koordinat, birim, boş değer kuralları): [`data-processing/VERI_STANDARDI.md`](data-processing/VERI_STANDARDI.md)
- Risk modeli kartı: [`data-processing/MODEL_KARTI.md`](data-processing/MODEL_KARTI.md)
- Raporlar: [Ay 2-3](data-processing/AY2_AY3_RAPOR.md) · [Ay 4-5](data-processing/AY4_AY5_RAPOR.md) · [Ay 6 final doğrulama](data-processing/AY6_RAPOR.md)
- Sunum notları (model ve rota): [`data-processing/SUNUM_NOTLARI.md`](data-processing/SUNUM_NOTLARI.md)

## Veri kaynakları

NASA FIRMS (VIIRS) · Open-Meteo (ERA5 ve tahmin) · AWS Terrain Tiles (SRTM) · ESA WorldCover 2021 · OpenStreetMap
