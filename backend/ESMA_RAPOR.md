# Esma: Veri Çekme & Backend raporu (Ay 2-6)

Tarih: 16.12.2026 · API v1.0.0 · Testler: backend 67/67, Sultan'ın `data-processing` testleri 45/45 (değişmedi).
Gerçek veriyle uçtan uca smoke test: 26/26 (FIRMS, Open-Meteo, Open-Topo-Data ve Overpass canlı).

## Plan → teslim

| Hafta | Plandaki görev | Yapılan | Dosya |
|---|---|---|---|
| H5 | FIRMS/Open-Meteo/OSM akış kontrolü; Göktürk araştırması | Üç kaynak canlı test edildi. FIRMS'te **S-NPP NRT verisinin 02.11.2026'da kesildiği** bulundu, NOAA-21/20'ye geçildi. Göktürk: aşağıda | `kaynaklar/` |
| H6 | Tarih/koordinat/birim standardı; retry/logging | UTC `...Z`, 5 ondalık, km/h; Retry-After, 429/5xx yeniden deneme, kaynak başına hız sınırı, ham yanıt arşivi | `http_istemci.py`, `veritabani.py` |
| H7 | Yükseklik cache; DEM ölçümü | Kalıcı önbellek, sıra: pilot DEM → Open-Topo-Data (toplu) → Open-Elevation. DEM: 30.6 m, 289 KB, 4 ms yükleme | `kaynaklar/yukseklik.py`, `PERFORMANS_RAPORU.md` |
| H8 | Uçtan uca pipeline, fallback, süre ölçümü | `pipeline.py`: adım raporu, kilit, kısmi başarı. Kaynak düşerse son bilinen veri, o da yoksa etiketli 2021 arşiv örneği. 20 nokta: 41 istek → 4 | `pipeline.py`, `ornek_veri.py` |
| H9-H12 | Model endpoint şemaları, zaman damgası zorunlu, testler, DB'ye kayıt | `POST /v1/model/risk`, `/v1/model/yayilim`, `/v1/model/gecmis`; tz'siz zaman 422; sonuçlar `model_sonuclari` tablosunda | `model_api.py`, `semalar.py` |
| H13 | Overpass yolları, highway normalizasyonu, erişilebilirlik | Sultan'ın `HIGHWAY_TIPI`'siyle; `/v1/yol-agi` profil başına hız/erişilebilirlik/eğim | `kaynaklar/osm.py`, `yol_api.py` |
| H14 | A* endpoint, süre ölçümü | Sultan'ın `/rota`'sına doğrulama, hata kodları, `meta.rota_hesap_ms`. p50 65 ms | `rota_api.py` |
| H15 | Tahliye endpoint; kritik alan cache | `/tahliye` + `/v1/kritik-alanlar` (7 gün önbellek, arka planda yenileme). Canlı Overpass: Muğla 424 alan | `osm.py` |
| H16 | Risk değişince rota yeniden hesap | `/v1/rota/izle`: `tehdit_surumu` değişirse Sultan'ın `rotayi_yeniden_degerlendir()` fonksiyonu çalışır | `yol_api.py` |
| H17-H18 | Tek pipeline; isim/response standardı; performans | `/v1` ön eki, ortak hata gövdesi, `meta`, metrikler | `izleme.py`, `main.py` |
| H19 | Pilot veri sabitleme, kesinti fallback'i | Pilot DEM/yol/kritik alan kopyaları, örnek veri | |
| H20 | Deployment sorunları, README | Dockerfile, render.yaml, Procfile, README | |
| H21 | Bug kapatma, sözleşmeyi dondurma | `api_sozlesmesi_v1.json` (31 endpoint) ve otomatik test | `api_sozlesmesi.py` |
| H22 | Deploy, env/API key yönetimi | `.env.example`, `ayarlar.py` (anahtarlar loglarda maskeli), `/debug-firms` kaldırıldı | |
| H23 | API dokümantasyonu, diyagram | `API_DOKUMANTASYON.md`, README'deki mermaid veri akışı | |
| H24 | Smoke test, örnek veri | `smoke_test.py` (26 kontrol), `ornek_veri/` | |

## Göktürk (H5)

Göktürk-1/-2 ve İMECE verileri kamuya açık bir API ile dağıtılmıyor; bu yüzden projeye bağlanmadı. Erişim, ücret ve lisans
için **resmi başvuru gerekiyor** (aşağıda "Esma'nın yapması gerekenler"). Bu raporda doğrulanmamış ücret veya lisans bilgisi
yazılmadı. Açık alternatifler: Sentinel-2 (10 m, yanık alan analizi) ve FIRMS'in `LANDSAT_NRT` ürünü (30 m aktif yangın,
`FIRMS_KAYNAK` listesine eklenerek hemen kullanılabilir).

## Esma'nın kendisinin yapması gerekenler

1. **MAP_KEY**: `backend/.env` dosyasına yazıldı (git'e girmez). Render'da panelden `MAP_KEY` olarak girilecek.
   Anahtar sohbette paylaşıldı; istenirse FIRMS sitesinden yenisi alınıp değiştirilebilir.
2. **GitHub**: repoya gönder, Sultan ve Sudenur'u ekle, `git tag v1.0.0 && git push --tags`.
3. **Render**: Blueprint ile deploy et; `CORS_KOKENLERI`'ni Sude'nin frontend adresiyle güncelle; ardından
   `python backend/smoke_test.py --url https://<adres>` çalıştır.
4. **Göktürk**: MSB / ilgili kuruma resmi bilgi talebi (erişim, ücret, lisans). Cevap gelene kadar FIRMS + Sentinel-2 devam.

## Uyum notları

### Sultan
- Fonksiyonlarına dokunulmadı; yalnızca `rota_api.py` uçlarına doğrulama, hata kodları, `meta`/`tehdit_surumu`,
  `dinamik_ruzgar_donusu` desteği ve canlı tehdit önbelleği eklendi. 45 testi geçiyor.
- Backend artık önerdiğin gibi VIIRS kullanıyor. Ancak S-NPP NRT kesildi: **model eğitiminde kullandığın arşiv S-NPP ise**
  canlı veri NOAA-20/21'den geliyor (aynı VIIRS cihazı, 375 m; model kartına not düşmek iyi olur).
- Kritik alan önceliği Türkiye geneli noktalar için yalnızca Muğla verisiyle hesaplanıyor; Muğla dışında `oncelik_skoru` 0.5 (nötr).
- Aralıkta canlı risk `kural_v2` dönüyor (model Mayıs-Ekim için). Sultan'ın 16.12'de eklediği geçmiş gün geri oynatma (`/v1/risk-haritasi?tarih=2021-08-03`) backend'e işlendi; kış demosunda bu kullanılmalı.

### Sudenur (frontend)
- `app.js` satır 194 zaten `veri.veri` okuyor, ✓. Eski adres yolları çalışmaya devam ediyor; istersen `/v1/...`'e geçebilirsin.
- `/bolgeler` yanıtındaki **`meta.kaynak_durumu`**: `ornek_veri` ise "canlı veri değil" bandı, `onbellek` ise tarih uyarısı göster.
- `risk_skoru`, `yangin_yonu_derece`, hava alanları **`null` olabilir** (`kaynak_hatasi` dolu olur). `app.js` 469/541'deki
  `bolge.risk_skoru * 100` null'da `0%` gösterir; `riskKategori` "veri-yok" yolunu kullanmalı.
- Yol tipi olarak `ana_yol / tali_yol / servis / orman_yolu` gelir (`servis` yeni). Geniş Muğla bbox'ında yalnızca ana/tali yollar döner.
  İlk istek sunucu açılışında önceden yüklenir; Overpass yavaşsa ilk açılışta 30-40 sn sürebilir, frontend zaman aşımını uzun tut.
- Hatalar artık `{"hata": {"kod", "mesaj"}}` biçiminde ve gerçek HTTP kodlarıyla (400/404/422/503) dönüyor.
- Deploy sonrası `config.js` içindeki `BACKEND_URL` canlı adrese çevrilmeli.
