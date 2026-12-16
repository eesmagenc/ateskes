# AteşKes — Frontend

Muğla için GIS tabanlı yangın risk, yayılım, tahliye ve rota arayüzü.
Leaflet.js + vanilla HTML/CSS/JavaScript; build adımı yok.

## Çalıştırma

1. Backend'i başlat (kök dizindeki README): `cd backend && uvicorn main:app --reload`
2. `frontend/` klasörünü bir statik sunucuyla aç, örneğin:
   - VS Code **Live Server** eklentisi, ya da
   - `cd frontend && python -m http.server 5500` → <http://127.0.0.1:5500>
3. Backend'e ulaşılamazsa arayüz **örnek veriyle** çalışır; header'da
   "Örnek veri" rozeti ve üstte "Tekrar dene" butonlu bir uyarı görünür.

Backend adresi tek yerde: `config.js` (yerelde `http://localhost:8000`,
canlıda `CANLI_BACKEND_URL`). CARTO altlık haritasının key'i `app.js`'te;
key'siz istekte karolar "API KEY REQUIRED" görseli olarak gelir.

## Dosyalar

| Dosya | Ne yapar |
|---|---|
| `index.html` | Sayfa iskeleti, paneller, betik sırası |
| `config.js` | Backend adresi (yerel / canlı) |
| `yardimci.js` | Ortak yardımcılar (`htmlKacis`) |
| `api.js` | Backend'le konuşan **tek** katman: zaman aşımı, hata ayrıştırma, `{"hata": ...}` yanıtlarını da hata sayma |
| `durum.js` | Yükleniyor göstergesi ve hata/bilgi şeridi |
| `arazi.js` | Eğim katmanı: AWS Terrain Tiles (SRTM 30 m) tarayıcıda çözülür, Sultan'ın `dem.py` yöntemiyle eğim hesaplanır |
| `model.js` | Risk modeli (risk_model_v1) hücre haritası, nokta değerlendirmesi |
| `senaryo.js` | Pilot senaryolar (Marmaris): yangın, tahmini yayılım, kritik alanlar, rotalar, dinamik önce/sonra |
| `rota.js` | "Neden bu rota?" açıklaması ve haritadan rota planlama |
| `mockData.js` | Örnek veri (veri sözleşmesiyle aynı alanlar; konumlar gerçek yamaçlarda) |
| `app.js` | Harita, katmanlar, filtreler, popup, dashboard, paneller, periyodik yenileme |
| `style.css` | Tüm stiller (telefon görünümü ≤ 640 px dahil) |
| `netlify.toml` | Netlify yayın ayarı |

## Kullanılan endpoint'ler

| Endpoint | Nerede |
|---|---|
| `/bolgeler` | Risk noktaları, filtreler, yayılma okları, popup |
| `/istatistikler` | Dashboard özeti (ulaşılamazsa haritadaki bölgelerden hesaplanır) |
| `/yollar` | Ana / tali / orman yolu katmanları (katman ilk açıldığında çekilir) |
| `/risk-haritasi?gun=0\|1` | Model Risk Haritası katmanı (bugün / yarın) |
| `/risk?lat&lon` | Popup'taki "Model Değerlendirmesi" |
| `/model-karti` | Dashboard model kartı |
| `/pilot`, `/senaryolar`, `/senaryolar/{id}` | Senaryolar paneli ve senaryo katmanları |
| `/mudahale`, `/rota` | "Neden bu rota?" ve rota planlama |

## Özellikler

- **Katmanlar:** risk noktaları (kümeleme), yayılma yönü okları, ana/tali/orman
  yolları, model risk haritası, arazi eğimi, risk ısı haritası, pilot senaryo
  (yangın + tahmini yayılım, kritik alanlar, rotalar). Lejant açık katmanlara göre güncellenir.
- **Filtreler:** risk seviyesi, hastane/okul çevresi (öncelik ≥ %90), yayılma
  hızı, min. öncelik / tahliye skoru / eğim.
- **Popup:** skorlar, rüzgar ve yayılma yönü, yükseklik, eğim (5 noktalı API ile
  DEM karşılaştırması), model değerlendirmesi.
- **Dashboard:** kritik bölgeler, risk dağılımı, tahliye önceliği (senaryo),
  risk modeli kartı ve metrikleri.
- **Senaryolar:** 4 pilot senaryo, tahliye öncelik listesi (durum filtresi),
  müdahale rotasının gerekçesi, A→B rota planlama (itfaiye / binek tahliye),
  dinamik senaryoda "şimdi / 1 saat sonra" ve değişim özeti.
- **Güncelleme:** 5 dakikada bir otomatik yenileme (sekme arka plandayken veya
  popup açıkken beklenir).
- **Erişilebilirlik:** klavye odağı, `aria-expanded`, Esc ile panel/popup
  kapatma, hareket azaltma tercihi.

## Canlıya alma (Netlify)

1. Netlify'da yeni site → GitHub reposu → **Base directory: `frontend`**,
   build komutu boş.
2. Esma backend'i deploy edince adresini `config.js` → `CANLI_BACKEND_URL`'e yaz.
   Backend **HTTPS** olmalı (HTTPS sitesinden HTTP isteği tarayıcıda engellenir).
3. Backend CORS'u şu an `allow_origins=["*"]`; canlıda Netlify adresiyle
   sınırlandırılması önerilir (Esma).

## Performans notu

Az nokta için marker kümeleme, çok nokta için ısı haritası kullanılır (Katmanlar
panelinden). Yollar ve eğim karoları yalnızca katman açıldığında indirilir; eğim
karoları bellekte önbelleklenir. Görünür alana göre veri çekme (lazy loading)
için `/bolgeler`'in bbox parametresi alması gerekiyor (aşağıda).

## Backend'den beklenenler (Esma / Sultan)

- `/bolgeler` FIRMS hatasında **200 + `{"hata": ...}`** dönüyor; 502 gibi bir hata
  kodu dönmeli (frontend iki durumu da yakalıyor).
- `/bolgeler`'e **bbox** parametresi (görünür alana göre veri çekme); şu an tüm
  Türkiye çekiliyor.
- `/istatistikler` yanıtında bölge adı yok.
- `/yollar` en fazla 150 segment döndürüyor (Muğla geneli için seyrek); Overpass
  hatası ile "yol yok" aynı mesajı veriyor.
- Dinamik senaryonun önce/sonra karşılaştırması (`eski_mudahale_rotasi.neden`,
  `durumu_degisen_alanlar`) `veri/senaryolar/dinamik_ruzgar_donusu.json`'da var ama
  bir endpoint'le sunulmuyor; frontend iki GeoJSON'u karşılaştırarak hesaplıyor.
  `/senaryolar` yanıtına `temel` alanı eklenirse `senaryo.js`'teki sabit eşleme kalkabilir.
- `/rota` ve `/mudahale` dinamik senaryoyu desteklemiyor (404).
