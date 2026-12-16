# AteşKes API Dokümantasyonu

## Base URL
http://localhost:8000

---

## Endpointler

### 1. GET /
API'nin çalışıp çalışmadığını kontrol eder.

**Örnek Yanıt:**
{"durum": "calisiyor", "proje": "AteşKes"}

---

### 2. GET /saglik
API sağlık kontrolü.

**Örnek Yanıt:**
{"durum": "✅ API çalışıyor"}

---

### 3. GET /yangin-noktalari
Türkiye'deki aktif yangın noktalarını risk skoruyla döndürür.

**Parametreler:**

| Parametre | Tip     | Varsayılan | Açıklama                  |
|-----------|---------|------------|---------------------------|
| min_risk  | float   | 0.0        | Minimum risk skoru (0-1)  |
| max_risk  | float   | 1.0        | Maksimum risk skoru (0-1) |
| limit     | int     | tümü       | Kaç nokta dönsün          |

**Örnek İstek:**
GET /yangin-noktalari?min_risk=0.2&limit=10

**Örnek Yanıt:**
{
  "toplam_nokta": 2,
  "veri": [
    {
      "bolge_id": "nokta_1",
      "lat": 36.95,
      "lon": 31.14,
      "risk_skoru": 0.306,
      "sicaklik": 31.1,
      "ruzgar_hizi": 9.5,
      "ruzgar_yonu": 189,
      "nem": 28,
      "yukseklik_metre": 34.0,
      "egim_derece": 5.7,
      "acq_date": "2026-09-08",
      "confidence": "100"
    }
  ]
}

**Alan Açıklamaları:**

| Alan             | Açıklama                              |
|------------------|---------------------------------------|
| bolge_id         | Nokta kimliği                         |
| lat / lon        | Koordinatlar                          |
| risk_skoru       | 0-1 arası risk (1 = çok tehlikeli)    |
| sicaklik         | °C cinsinden sıcaklık                 |
| ruzgar_hizi      | km/h cinsinden rüzgar hızı            |
| ruzgar_yonu      | Derece cinsinden rüzgar yönü          |
| nem              | % cinsinden nem                       |
| yukseklik_metre  | Deniz seviyesinden yükseklik          |
| egim_derece      | Arazi eğimi (derece)                  |
| acq_date         | Verinin alındığı tarih                |
| confidence       | FIRMS güven skoru (0-100)             |

---

## Risk Skoru Nasıl Hesaplanır?

Risk skoru 0 ile 1 arasındadır:

| Skor        | Anlam          |
|-------------|----------------|
| 0.0 - 0.2   | 🟢 Düşük risk  |
| 0.2 - 0.5   | 🟡 Orta risk   |
| 0.5 - 0.8   | 🟠 Yüksek risk |
| 0.8 - 1.0   | 🔴 Kritik risk |

Hesaplamada kullanılan faktörler (`hesaplamalar.risk_skoru`, her biri önce 0-1'e normalize edilir):
- Sıcaklık 10-40 °C (ağırlık: %28)
- Nem 80-15 %, ters yönde (ağırlık: %28)
- Rüzgar hızı 0-50 km/s (ağırlık: %24)
- Arazi eğimi 0-35° (ağırlık: %20)

> Bu kural tabanlı skor artık **yedek** yöntemdir. Muğla için Mayıs-Ekim'de veriyle eğitilmiş risk modeli
> kullanılır: `GET /risk` (aşağıda). Model 2024 test yılında kural skoruna göre en riskli %10'da 2.5 kat daha fazla
> yangın yakaladı (bkz. `data-processing/AY2_AY3_RAPOR.md`).

---

## Rota, Tahliye ve Risk Modeli Endpointleri (Sultan)

Kaynak: `backend/rota_api.py` (`main.py`'de `app.include_router(rota_router)`). Rota/tahliye şu an pilot bölge
**Marmaris** (bbox `36.79, 28.17, 36.90, 28.32`) için; dışındaki noktalar `400` döner.
Yangın kaynağı: `?senaryo=<id>` verilirse demo senaryosu, verilmezse veritabanındaki gerçek FIRMS noktaları.

| Endpoint | Ne döner |
|---|---|
| `GET /pilot` | Pilot bbox, yol ağı boyutu, itfaiye ve toplanma alanları |
| `GET /senaryolar` | Demo senaryoları: `dusuk_risk`, `yuksek_risk`, `hizli_yayilim_dik`, `dinamik_ruzgar_donusu` |
| `GET /senaryolar/{id}` | Senaryonun tüm sonucu, **GeoJSON FeatureCollection** |
| `GET /rota?bas_lat&bas_lon&hedef_lat&hedef_lon&profil=itfaiye\|tahliye&senaryo` | Yangına ve eğime duyarlı rota + en kısa rotayla karşılaştırma ve Türkçe açıklama |
| `GET /tahliye?senaryo&limit` | Kritik alanların tahliye listesi: `ACIL / HAZIRLIK / IZLE`, varış ve güvenlik payı (dk) |
| `GET /mudahale?senaryo` | En uygun itfaiyeden yangının arka tarafına rota |
| `GET /tehdit-izgarasi?senaryo&adim` | Isı haritası için `[[lat, lon, tehdit], ...]` + 1 ve 3 saatlik tahmini çevre |
| `GET /risk?lat&lon[&gun=0\|1][&sicaklik&nem&ruzgar&egim]` | Noktanın yangın çıkma riski. `yontem`: `model_v1` veya `kural_v2` (yedek), `neden` alanı neden yedeğe düşüldüğünü söyler |
| `GET /risk-haritasi?gun=0\|1` | Muğla 0.1° hücrelerinde model riski (208 hücre): `olasilik`, `goreli_risk`, `seviye`, `fwi` |
| `GET /risk-haritasi?tarih=2021-08-03` | **Geçmiş gün geri oynatma** (2019-2024, Mayıs-Ekim): model o günün gerçek hava/FWI değerleriyle çalışır, `gercek_yangin` o gün çıkan yangınları işaretler. Sezon dışı (kış) demolar için. Kapsam dışı tarih → 400 |
| `GET /model-karti` | Model kartı: özellikler, eğitim yılları, doğrulama/test metrikleri, kapsam |

**GeoJSON katmanları** (`properties.katman`): `yangin`, `tahmini_cevre`, `tahmini_cevre_kotu`, `rota_mudahale`,
`rota_en_kisa_reddedilen`, `kritik_alan`, `rota_tahliye`. Frontend stilini bu alana göre seçebilir.

**`/risk` yanıt örneği (Mayıs-Ekim, Muğla):**
```json
{"yontem": "model_v1", "olasilik": 0.0041, "goreli_risk": 3.7, "seviye": "orta",
 "fwi": 48.2, "fwi_sinifi": "cok_yuksek", "tarih": "2026-08-14", "hucre_id": "h_04_11",
 "hava": {"sicaklik_maks": 36.1, "nem_min": 18.0, "ruzgar_maks": 27.4, "yagis": 0.0}}
```
`goreli_risk` = o günün olasılığı / ortalama gün. Seviyeler: <0.75 çok düşük, 0.75-2 düşük, 2-4 orta, 4-8 yüksek, ≥8 çok yüksek.

---

## Notlar
- Veriler NASA FIRMS (MODIS_NRT) kaynağından anlık çekilmektedir.
- Hava durumu Open-Meteo API'den alınmaktadır.
- Yükseklik ve eğim verisi OpenTopoData API'den alınmaktadır.