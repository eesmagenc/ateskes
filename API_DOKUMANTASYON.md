# AteşKes API Dokümantasyonu — v1 (sözleşme donduruldu)

Sorumlu: Esma (backend). Rota/tahliye/risk modeli endpoint'lerinin hesaplama mantığı: Sultan.
Canlı ve her zaman güncel referans: **`/docs`** (Swagger) ve **`/redoc`**. Bu belge özet ve kullanım rehberidir.

| | |
|---|---|
| Yerel | `http://127.0.0.1:8000` |
| Canlı | Render'a deploy edilince `https://<servis-adı>.onrender.com` (README → Deployment) |
| Sürüm | `1.0.0`. Sözleşme `backend/api_sozlesmesi_v1.json` dosyasında donduruldu |
| Biçim | JSON, UTF-8. Koordinat EPSG:4326, zaman UTC ISO 8601 (`...Z`), birimler `data-processing/VERI_STANDARDI.md` |

## Sürümleme ve uyumluluk

- Belgelenen yollar **`/v1/...`**. Ay 1-5'teki ön eksiz yollar (`/bolgeler`, `/yollar`, `/istatistikler`, `/rota`...) aynı
  şekilde çalışmaya devam eder (frontend kırılmasın diye), ama Swagger'da gösterilmez. Yeni kod `/v1` kullanmalı.
- v1 kuralı: alan veya endpoint **silinmez, yeniden adlandırılmaz**, isteğe bağlı parametre zorunlu yapılmaz; yalnızca
  ekleme yapılır. `python api_sozlesmesi.py` bunu denetler; `tests/test_sozlesme.py` her test koşusunda çalışır.

## Ortak davranışlar

**Hata biçimi:** bütün hatalar (400/404/409/422/5xx) aynı yapıda döner:
```json
{"hata": {"kod": "PILOT_BOLGE_DISI", "mesaj": "Nokta (38.0, 28.2) pilot bölge dışında.",
          "detay": {"pilot_bbox": [36.79, 28.17, 36.9, 28.32]}},
 "istek_id": "cd85a46ab7f7"}
```
Sık kodlar: `GECERSIZ_GIRDI` (422, `detay` alan alan listeler), `GECERSIZ_ARALIK`, `GECERSIZ_BBOX`, `BBOX_COK_BUYUK`,
`PILOT_BOLGE_DISI`, `BASLANGIC_HEDEF_AYNI`, `GECERSIZ_PROFIL`, `SENARYO_YOK`, `AKTIF_YANGIN_YOK`, `BOLGE_YOK`,
`ROTA_YOK`, `MODEL_ZAMAN_KAPSAMI_DISI`, `EKSIK_GIRDI`, `DIS_SERVIS_HATASI`, `SUNUCU_HATASI` (yığın izi istemciye gönderilmez).

**Başlıklar:** her yanıtta `X-Istek-Id` (istemci gönderirse aynısı) ve `X-Isleme-Suresi-Ms` bulunur. Hata bildirirken
istek kimliğini iletin; sunucu logunda aynı kimlikle bulunur.

**`meta` alanı:** v1 yanıtlarının çoğunda `{"api_surumu", "veri_surumu", "yanit_zamani", "hesaplama_ms", ...}` bulunur.
Rota/tahliye/müdahale yanıtlarında ayrıca `tehdit_surumu` vardır. İki yanıt aynı `tehdit_surumu`nu taşıyorsa **aynı
yangın durumuyla** hesaplanmıştır (`senaryo:<id>` ya da `canli:<son güncelleme>:<kayıt sayısı>`).

---

## 1. Sistem

| Endpoint | Açıklama |
|---|---|
| `GET /v1/` | Çalışıyor mu |
| `GET /v1/saglik` | Sağlık kontrolü, dış servise gitmez. DB sorunluysa **503**. Alanlar: `kontroller`, `eksik_ayarlar`, `son_veri_guncelleme`. Render health-check bunu kullanır (`/saglik`) |
| `GET /v1/saglik/kaynaklar` | Dış kaynakların durumu: bu süreçteki çağrı/hata/süre istatistikleri, son veri hattı adımları, yükseklik önbelleği boyutu. **MAP_KEY asla döndürülmez** |
| `GET /v1/surum` | API, model (`risk_model_v1`, oluşturma zamanı) ve veri sürümleri |
| `GET /v1/metrikler` | Endpoint başına istek sayısı, 4xx/5xx, p50/p95/maks süre; dış servis süreleri |
| `POST /v1/pipeline/calistir?limit=60` | Veri hattını elle çalıştırır. `YONETICI_ANAHTARI` tanımlıysa `X-Yonetici-Anahtari` başlığı gerekir; canlıda anahtar tanımlı değilse kapalıdır (403). Başka çalıştırma sürüyorsa 409 |
| `GET /v1/pipeline/son` | Son çalıştırmanın adım adım raporu |

> Ay 1'deki `GET /debug-firms` **kaldırıldı**, çünkü MAP_KEY'i URL içinde yanıtta gösteriyordu.

## 2. Bölgeler (aktif yangın noktaları)

### `GET /v1/bolgeler`

| Parametre | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `limit` | int 1-500 | 20 | En çok nokta |
| `min_risk`, `max_risk` | float 0-1 | 0, 1 | Risk aralığı (`min_risk > max_risk` → 400) |
| `yenile` | bool | false | Tazelik süresini beklemeden dış servislerden yeniden çek |

Veri DB'den okunur. Son başarılı güncellemenin üzerinden `BOLGE_TAZELIK_DK` (30 dk) geçmişse önce veri hattı çalışır:
**NASA FIRMS (VIIRS NOAA-21 + NOAA-20) → yükseklik/eğim → Open-Meteo → kritik alanlar → Sultan'ın formülleri → DB**.
"Aktif nokta", son başarılı FIRMS taramasında görülen noktadır.

`meta.kaynak_durumu`:

| Değer | Anlamı | Frontend ne yapmalı |
|---|---|---|
| `taze` | Son güncelleme 30 dk'dan yeni | Normal göster |
| `yenilendi` | Bu istekte dış servislerden çekildi | Normal göster |
| `onbellek` | Dış servis hatası; son bilinen veri | "Veriler X tarihli" uyarısı (`son_guncelleme`) |
| `ornek_veri` | Dış servis hatası **ve** DB boş → 29.07.2021 Marmaris yangını arşiv verisi | **"Canlı veri değil"** bandı (`uyari`) |
| `bos` | Servisler çalışıyor, aktif yangın yok | "Aktif yangın yok" mesajı |

Örnek (16.12.2026, gerçek veri):
```json
{"toplam_nokta": 1,
 "veri": [{"bolge_id": "nokta_37.01692_39.10568", "lat": 37.01692, "lon": 39.10568,
           "risk_skoru": 0.081, "oncelik_skoru": 0.5, "tahliye_skoru": 0.041,
           "yangin_yonu_derece": 297.0, "yayilma_hizi": "yavas",
           "yukseklik_metre": 389.0, "egim_derece": 0.4, "egim_yonu": "duz",
           "sicaklik": 11.3, "nem": 69.0, "ruzgar_hizi": 4.0,
           "guncelleme_zamani": "2026-12-16T13:31:53.865Z",
           "kaynak": "NASA FIRMS VIIRS_NOAA21_NRT", "tespit_zamani": "2026-12-16T10:55:00Z",
           "guven": "nominal", "frp": 9.92, "son_gorulme_zamani": "2026-12-16T13:31:53.865Z",
           "veri_surumu": "vs-6d9bd1d2fc", "kaynak_hatasi": null,
           "acq_date": "2026-12-16", "confidence": "nominal"}],
 "meta": {"api_surumu": "1.0.0", "veri_surumu": "vs-6d9bd1d2fc", "yanit_zamani": "2026-12-16T13:32:58Z",
          "hesaplama_ms": 4.5, "kaynak_durumu": "taze", "son_guncelleme": "2026-12-16T13:31:53.865Z", "uyari": null}}
```

| Alan | Açıklama |
|---|---|
| `risk_skoru` | 0-1, Sultan'ın kural tabanlı skoru (`hesaplamalar.risk_skoru`: sıcaklık %28, kuruluk %28, rüzgar %24, eğim %20). Hava alınamadıysa `null` |
| `oncelik_skoru` | 20 km içindeki en yakın kritik alanın önceliği (hastane 1.0 … köy 0.7); yoksa 0.5 |
| `tahliye_skoru` | risk × öncelik |
| `yangin_yonu_derece` | Rüzgarın **geldiği** yön (meteorolojik). Yangın ters yöne (+180°) ilerler. `null` olabilir |
| `yayilma_hizi` | `yavas / orta / hizli` (rüzgar × eğim çarpanı, Sultan v2) |
| `egim_derece`, `egim_yonu` | 5 noktalı merkezi fark; yön 8 yönden biri ya da `duz` |
| `tespit_zamani`, `guven`, `frp` | Uydu tespit zamanı (UTC), `dusuk/nominal/yuksek`, yangın radyatif gücü (MW) |
| `tespit_sayisi` | Aynı yangının iki uydu/geçişteki tespitleri birleştirildiyse kaç tespit olduğu (yalnızca veri hattı çıktısında) |
| `kaynak_hatasi` | `null` = tüm alanlar alındı. Örn. `"open_meteo"` → hava alanları `null` (sahte değer üretilmez) |
| `acq_date`, `confidence` | Ay 1 uyumluluğu |

| Endpoint | Açıklama |
|---|---|
| `GET /v1/bolgeler/{bolge_id}` | Tek kayıt; yoksa 404 `BOLGE_YOK` |
| `GET /v1/istatistikler` | `toplam_bolge`, `ortalama_risk`, `en_yuksek_riskli_3` (Sudenur, dashboard) |

## 3. Yol ağı, kritik alanlar, dinamik rota (Esma · Ay 4)

| Endpoint | Açıklama |
|---|---|
| `GET /v1/yollar?min_lat&min_lon&max_lat&max_lon[&egim_ekle&kaynak&limit]` | Yollar: `tip` = `ana_yol / tali_yol / servis / orman_yolu` (Sultan'ın `yol_agi.HIGHWAY_TIPI` normalizasyonu) ve `egim_derece`. bbox en çok 2°×2°. Pilot bbox içinde yol ağı kopyası kullanılır (anında, eğim DEM'den yol boyunca). Dışında canlı Overpass: ilk sorgu 20-40 sn, sonra 24 saat önbellek. Geniş alanda (>0.05 derece²) yalnızca ana ve tali yollar döner. Overpass düşerse ve bbox pilotla kesişiyorsa kopyaya düşülür (`meta.uyari`) |
| `GET /v1/yol-agi?profil=itfaiye\|tahliye&bicim=geojson\|graf[&bbox&yol_tipi&limit]` | Pilot yol **grafı** (21.888 düğüm, 45.187 kenar). `geojson`: her yolda `hiz_kmsa`, `erisilebilirlik` (profil katsayısı), `egim_ort/maks_yuzde`, `sinir_ustu_egim`, `profil_icin_kapali_kesim`. `graf`: düğüm ve kenar listesi |
| `GET /v1/kritik-alanlar[?tip&yenile]` | Hastane/okul/huzurevi/köy (Overpass, Muğla geneli) ile pilot kopyadaki otel/kamp/sağlık ocağı. SQLite'ta 7 gün geçerli. Bayatsa eldeki liste hemen döner, yenileme arka planda yapılır (`meta.guncelleme.arka_planda_yenileniyor`) |
| `POST /v1/rota/izle` | Gövde `{bas_lat, bas_lon, hedef_lat, hedef_lon, profil, senaryo?}` → **201**, `id`, rota GeoJSON, `tehdit_surumu` |
| `GET /v1/rota/izle/{id}[?senaryo=]` | Yangın durumu değiştiyse (`tehdit_surumu` farklıysa) rota Sultan'ın `rotayi_yeniden_degerlendir()` fonksiyonuyla yeniden değerlendirilir: `durum` = `gecerli / degisti / kesildi`, Türkçe `neden`, `kesilen_km`, `onceki_rota`. Değişmediyse hesap yapılmaz (`yeniden_hesaplandi: false`) |
| `GET /v1/rota/izle[?degerlendir=true]` | İzlenen rotalar; `degerlendir=true` hepsini güncel tehditle kontrol eder |
| `DELETE /v1/rota/izle/{id}` | 204 |

Canlı akış: veri hattı her 30 dk'da yeni FIRMS/hava verisi yazar, `tehdit_surumu` değişir ve izlenen rota bir sonraki
sorguda otomatik yeniden değerlendirilir. Demo: `?senaryo=yuksek_risk` ile oluşturun, `?senaryo=dinamik_ruzgar_donusu`
ile sorgulayın.

## 4. Model servisleri (Esma · Ay 3, modeller Sultan)

### `POST /v1/model/risk`
```json
{"lat": 37.03, "lon": 28.35, "zaman_damgasi": "2026-08-14T12:00:00+03:00",
 "sicaklik": 36, "nem": 20, "ruzgar_hizi": 30, "egim_derece": 12, "kaydet": true}
```
- `zaman_damgasi` **zorunlu** ve saat dilimli olmalı (yoksa 422). Model yalnızca bugün ve yarın için üretir; gün Türkiye
  saatine göre hesaplanır. Aksi halde 422 `MODEL_ZAMAN_KAPSAMI_DISI`.
- Hava alanları isteğe bağlıdır. Verilmezse canlı Open-Meteo ve FWI kullanılır; o da yoksa 422 `EKSIK_GIRDI`.
- Yanıt: `{istek, sonuc, meta}`. `sonuc.yontem`: `model_v1` (Muğla, Mayıs-Ekim) ya da `kural_v2` (yedek, `neden` alanıyla).
  `meta.model_surumu`, `meta.model_olusturma`, `meta.kayit_id` (sonuç `model_sonuclari` tablosuna yazıldı).

### `POST /v1/model/yayilim`
```json
{"lat": 36.876, "lon": 28.232, "zaman_damgasi": "2026-08-14T12:00:00Z",
 "ruzgar_hizi": 35, "ruzgar_yonu": 315, "sicaklik": 38, "nem": 18, "ufuk_saat": [1, 3]}
```
Yanıttaki `sonuc` alanları: `bas_yonu_derece`/`bas_yonu`, `bas_yayilma_m_sa`, `arka_yayilma_m_sa`, `yayilma_hizi`,
`belirsizlik` (±%35 bant), `egim_derece` ile `egim_kaynagi` (istek / pilot_dem / varsayılan), `yakit_orani` ve
`tahmini_cevre` (GeoJSON; her ufuk için `tahmini_cevre` ve `tahmini_cevre_kotu` poligonları).

| Endpoint | Açıklama |
|---|---|
| `GET /v1/model/gecmis?tur=risk\|yayilim&limit` | Kaydedilmiş model sonuçları |
| `GET /v1/model/surum` | `/v1/surum` ile aynı |

## 5. Rota, tahliye, senaryolar, risk modeli (Sultan)

Hesaplama `data-processing/` içindedir (rota.py, tahliye.py, yayilim.py, senaryolar.py, risk_modeli.py). Rota ve tahliye
şu an pilot bölge **Marmaris** için çalışır (bbox `36.79, 28.17, 36.90, 28.32`); dışındaki noktalar 400 `PILOT_BOLGE_DISI`.
Yangın kaynağı: `?senaryo=<id>` verilirse demo senaryosu, verilmezse DB'deki gerçek FIRMS noktalarından pilot bbox içindekiler
kullanılır (yoksa 404 `AKTIF_YANGIN_YOK`).

| Endpoint | Ne döner |
|---|---|
| `GET /v1/pilot` | Pilot bbox, yol ağı boyutu, itfaiye ve toplanma alanları |
| `GET /v1/senaryolar` | `dusuk_risk`, `yuksek_risk`, `hizli_yayilim_dik`, `dinamik_ruzgar_donusu` |
| `GET /v1/senaryolar/{id}` | Senaryonun tüm sonucu, GeoJSON FeatureCollection (`properties.katman`) |
| `GET /v1/rota?bas_lat&bas_lon&hedef_lat&hedef_lon&profil&senaryo` | Önerilen rota, en kısa rota ve Türkçe `aciklama`. Başlangıç = hedef (<30 m) → 400; yola 2 km'den uzak nokta → `meta.uyarilar` |
| `GET /v1/tahliye?senaryo&limit` | `ACIL / HAZIRLIK / IZLE` listesi, güvenlik payı (dk) |
| `GET /v1/mudahale?senaryo` | En uygun itfaiyeden yangının arka tarafına rota |
| `GET /v1/tehdit-izgarasi?senaryo&adim` | Isı haritası `[[lat, lon, tehdit], ...]`, 1 ve 3 saatlik tahmini çevre |
| `GET /v1/risk?lat&lon[&gun&sicaklik&nem&ruzgar&egim]` | Model riski (GET, Sultan'ın orijinal biçimi). Zaman damgalı ve kayıtlı sürüm: `POST /v1/model/risk` |
| `GET /v1/risk-haritasi?gun=0\|1` | Muğla 0.1° hücrelerinde (208) model riski |
| `GET /v1/risk-haritasi?tarih=2021-08-03` | **Geçmiş gün geri oynatma** (Sultan; 2019-2024, Mayıs-Ekim): model o günün gerçek hava/FWI değerleriyle çalışır, `gercek_yangin` o gün çıkan yangınları işaretler. Kış demosu için. Kapsam dışı tarih → 400 `GECERSIZ_TARIH` |
| `GET /v1/model-karti` | Model kartı |

`dinamik_ruzgar_donusu` artık `/rota`, `/tahliye`, `/mudahale` ve `/tehdit-izgarasi` uçlarında da kullanılabilir
(rüzgar döndükten **sonraki** durum).

## 6. Veri kaynakları

| Kaynak | Kullanım | Anahtar | Yedek |
|---|---|---|---|
| NASA FIRMS, VIIRS NOAA-21 + NOAA-20 NRT (375 m) | Aktif yangın | `MAP_KEY` | Son bilinen DB verisi, sonra 2021 arşiv örneği |
| Open-Meteo Forecast | Anlık hava (toplu, 50 nokta/istek) | yok | Önceki değer; yoksa `null` + `kaynak_hatasi` |
| Pilot DEM (SRTM tabanlı, 30 m) → Open-Topo-Data SRTM 30 m → Open-Elevation | Yükseklik/eğim (kalıcı önbellek) | yok | sırayla |
| OpenStreetMap / Overpass | Yollar, kritik alanlar | yok | Pilot bölge kopyası |
| Sultan'ın model ve pilot verileri | Risk modeli, yol grafı, senaryolar | yok | Kural tabanlı skor |

> **Not (16.12.2026):** FIRMS `VIIRS_SNPP_NRT` ürününün verisi 02.11.2026'da kesildi (`/api/data_availability`).
> Bu yüzden varsayılan `VIIRS_NOAA21_NRT,VIIRS_NOAA20_NRT` (aynı VIIRS cihazı). `FIRMS_KAYNAK` ile değiştirilebilir.
