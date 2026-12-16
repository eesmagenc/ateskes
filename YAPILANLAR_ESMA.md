# Esma'nın görevleri: yapılanlar ve değişiklikler (16.12.2026)

Bu dosya, Esma'nın 6 aylık plandaki (Ay 2-6, Hafta 5-24) görevleri için yapılan **bütün** değişikliklerin listesidir.
Hafta hafta tablo için: `backend/ESMA_RAPOR.md`. Teknik ayrıntı: `CHANGELOG.md`, `API_DOKUMANTASYON.md`.

## 1. Doğrulama sonucu (gerçek verilerle)

| Kontrol | Sonuç |
|---|---|
| Backend testleri | **67/67 geçti** |
| Sultan'ın testleri (`data-processing`) | **45/45 geçti** (onun koduna dokunulmadı) |
| Gerçek sunucuya smoke test (26 kontrol) | **26/26 geçti**: `MAP_KEY tanımlı=True`, `kaynak_durumu=taze` |
| NASA FIRMS (senin anahtarınla) | 27 gerçek uydu tespiti, birleştirilince 24 yangın noktası (16.12.2026) |
| Open-Meteo | 24 nokta tek istekte, gerçek sıcaklık/nem/rüzgar |
| Open-Topo-Data (yükseklik) | 24 nokta tek istekte, gerçek yükseklik ve eğim |
| Overpass (OSM) | Muğla'da 424 kritik alan (11 hastane, 53 okul, 151 köy...), gerçek yollar |
| Uçtan uca veri hattı | 3.7 saniye (Ay 1'de 20 nokta için 41 istek ve 20+ sn → şimdi 4 istek) |

## 2. Önemli bulgu: FIRMS uydusu değiştirildi

- Ay 1'de MODIS kullanılıyordu; Sultan'ın veri standardı VIIRS'e geçilmesini önermişti.
- FIRMS'in kendi veri durumu servisi (`/api/data_availability`) kontrol edildi: **`VIIRS_SNPP_NRT` verisi 02.11.2026'da
  kesilmiş**. Bu ürünle sorgu 0 kayıt dönüyordu; sistem "yangın yok" sanacaktı.
- NOAA-20 ve NOAA-21 uydularında **aynı VIIRS cihazı** var (375 m çözünürlük, aynı CSV alanları) ve verileri güncel.
  Bu yüzden S-NPP'nin yerine geçiyorlar.
- Varsayılan değer: `FIRMS_KAYNAK=VIIRS_NOAA21_NRT,VIIRS_NOAA20_NRT`. İki uydu birlikte sorgulanıyor (günde daha çok geçiş).
  Aynı yangının iki uydudaki tespiti ~400 m içinde birleştiriliyor (`tespit_sayisi` alanı). Bir uydu servisi
  çökerse diğeriyle devam ediliyor.
- Değiştirilen dosyalar: `backend/ayarlar.py`, `backend/kaynaklar/firms.py`, `.env.example`, testler (3 yeni test).

## 3. Yeni dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `backend/ayarlar.py` | Tüm ayarlar tek yerden (.env / ortam değişkeni); anahtarlar loglarda maskelenir |
| `backend/http_istemci.py` | Dış servis istekleri: yeniden deneme, zaman aşımı, hız sınırı, ham yanıt arşivi, istatistik |
| `backend/kaynaklar/firms.py` | NASA FIRMS (VIIRS NOAA-21 + NOAA-20), tekilleştirme |
| `backend/kaynaklar/meteo.py` | Open-Meteo, 50 nokta/istek toplu |
| `backend/kaynaklar/yukseklik.py` | Yükseklik: önbellek → pilot DEM → Open-Topo-Data → Open-Elevation |
| `backend/kaynaklar/osm.py` | Overpass yolları (24 saat önbellek), pilot yol kopyası, kritik alanlar (7 gün önbellek, arka planda yenileme) |
| `backend/pipeline.py` | Veri hattı: FIRMS → yükseklik → hava → kritik alanlar → risk → DB |
| `backend/ornek_veri.py` + `ornek_veri/` | Servis kesilirse: 29.07.2021 Marmaris yangınının gerçek arşiv verisi (etiketli) |
| `backend/izleme.py` | Loglama, istek kimliği, süre metrikleri, standart hata biçimi |
| `backend/semalar.py` | Giriş/çıkış şemaları (Pydantic) |
| `backend/model_api.py` | `POST /v1/model/risk`, `/v1/model/yayilim`, `GET /v1/model/gecmis` |
| `backend/yol_api.py` | `/v1/yollar`, `/v1/yol-agi`, `/v1/kritik-alanlar`, `/v1/rota/izle` (dinamik rota) |
| `backend/surumler.py` | API, model ve veri sürümleri |
| `backend/api_sozlesmesi.py` + `api_sozlesmesi_v1.json` | Dondurulmuş API sözleşmesi (31 endpoint) ve denetimi |
| `backend/smoke_test.py` | Çalışan sunucuya 26 uçtan uca kontrol |
| `backend/performans_olc.py` + `PERFORMANS_RAPORU.md` | Endpoint süre ölçümü ve rapor |
| `backend/tests/` | 67 test (dış servislere gitmeden, sahte HTTP ile) |
| `backend/requirements.txt`, `requirements-dev.txt` | Backend bağımlılıkları (sürümleri sabit) |
| `backend/ESMA_RAPOR.md` | Hafta hafta plan → teslim tablosu, Sultan/Sudenur uyum notları |
| `Dockerfile`, `.dockerignore`, `render.yaml`, `Procfile` | Deployment (Render / Railway / Docker) |
| `.env.example` | Ortam değişkenleri örneği |
| `CHANGELOG.md` | Değişiklik günlüğü (v1.0.0) |
| `YAPILANLAR_ESMA.md` | Bu dosya |

## 4. Değiştirilen dosyalar

| Dosya | Değişiklik |
|---|---|
| `backend/main.py` | Yeniden yazıldı: `/v1` ön eki (eski yollar da çalışıyor), sağlık/sürüm/metrik uçları, açılışta ısıtma (model, pilot veri, Muğla yolları), CORS ayarı |
| `backend/veritabani.py` | Yeni sütunlar (kaynak, tespit zamanı, güven, FRP, kaynak hatası...), otomatik geçiş, önbellek tabloları. Sudenur'un fonksiyon adları korundu |
| `backend/rota_api.py` (Sultan'ın) | Yalnızca giriş doğrulaması, hata kodları, `meta`/`tehdit_surumu`, dinamik senaryo desteği. Hesaplama mantığına dokunulmadı |
| `backend/yol_verisi.py` | Eski fonksiyon adı korunarak yeni `osm.py`'ye yönlendirildi |
| `API_DOKUMANTASYON.md` | Baştan yazıldı (v1, tüm uçlar, hata biçimi, örnekler) |
| `README.md` | Kurulum, .env, testler, deployment, veri akışı diyagramı |
| `requirements.txt` (kök) | UTF-16'dan UTF-8'e çevrildi (pip/Docker okuyamıyordu). İçerik aynı |
| `.gitignore` | `backend/veri/`, `*.db-wal`, `*.db-shm` eklendi |

## 5. Silinenler

| Ne | Neden |
|---|---|
| `GET /debug-firms` endpoint'i | **Güvenlik açığıydı**: MAP_KEY'i yanıtın içinde gösteriyordu |
| `backend/test_veritabani.py` | Çalıştırılınca gerçek veritabanına yazıyordu; `backend/tests/test_veritabani.py` olarak güvenli teste çevrildi |
| `backend/backend` | 1 baytlık boş, yanlışlıkla oluşmuş dosya |

## 6. Senin yapman gerekenler (ben yapamadım, hesap/yetki gerekiyor)

1. **GitHub**: projeyi repoya gönder, Sultan ve Sudenur'u ekle. Sonra sürüm etiketi: `git tag v1.0.0` ve `git push --tags`.
   `backend/.env` dosyası `.gitignore`'da olduğu için anahtarın GitHub'a **gitmez**. Yine de göndermeden önce `git status`
   çıktısında `.env` görünmediğini kontrol et.
2. **Render'a deploy**: render.com → New + → Blueprint → repo. Panelde `MAP_KEY` değerini gir. Sude'nin frontend adresi
   belli olunca `CORS_KOKENLERI`'ni güncelle. Sonra: `python backend/smoke_test.py --url https://<render-adresi>`.
3. **MAP_KEY**: anahtarın bu sohbette yazıldı. Güvenlik için istersen FIRMS sitesinden yeni bir anahtar alıp `backend/.env`
   dosyasında ve Render panelinde değiştir.
4. **Göktürk (Hafta 5)**: Göktürk/İMECE verisi açık bir API ile verilmiyor. Erişim, ücret ve lisans için resmi kuruma yazılı
   bilgi talebi gönderilmesi gerekiyor. Cevap gelene kadar sistem FIRMS ile çalışıyor; alternatif olarak FIRMS'in
   `LANDSAT_NRT` ürünü (30 m) `FIRMS_KAYNAK` listesine eklenebilir.

## 7. Sultan ve Sude ile uyum: söylemen gerekenler

**Sultan'a:**
- Kodundaki fonksiyonlara dokunulmadı, 45 testin geçiyor. `rota_api.py`'ye yalnızca doğrulama/hata kodları/meta eklendi.
- VIIRS önerin uygulandı. Ancak S-NPP NRT kesildiği için canlı veri NOAA-20/21'den geliyor. Model S-NPP arşiviyle
  eğitildiyse model kartına bir not eklemesi iyi olur (aynı cihaz, fark küçük beklenir).
- Muğla dışındaki noktalarda kritik alan önceliği 0.5 (nötr), çünkü kritik alan verisi Muğla için.
- Aralıkta canlı risk `kural_v2` dönüyor (model Mayıs-Ekim için). Senin bugün eklediğin geçmiş gün geri oynatma (`/risk-haritasi?tarih=`) benim sürümüme işlendi; kış demosunda bu kullanılabilir.

**Sude'ye:**
- Eski adresler (`/bolgeler`, `/yollar`, `/istatistikler`) aynen çalışıyor, `app.js`'te değişiklik **zorunlu değil**.
- `/bolgeler` yanıtında yeni `meta.kaynak_durumu` alanı var: `ornek_veri` ise ekranda "canlı veri değil" uyarısı,
  `onbellek` ise "son güncelleme: ..." uyarısı gösterilmeli.
- `risk_skoru`, `yangin_yonu_derece`, hava alanları bazen **`null`** gelebilir (servis hatasında sahte değer üretmiyoruz).
  `riskKategori` bunu "veri-yok" olarak işliyor ✓, ama `app.js` satır 469 ve 541'deki `bolge.risk_skoru * 100` null'da
  `0%` gösterir; orada da "—" gösterilmeli.
- Yol tiplerine `servis` eklendi (`ana_yol / tali_yol / servis / orman_yolu`). Muğla geneli istekte yalnızca ana/tali yollar gelir.
- Yollar sunucu açılırken önceden yükleniyor (istek 0.1 sn). Sunucu yeni açıldıysa ilk istek 30-40 sn sürebilir.
- Hatalar artık `{"hata": {"kod", "mesaj"}}` biçiminde ve doğru HTTP kodlarıyla geliyor.
- Deploy sonrası `frontend/config.js` içindeki `BACKEND_URL` Render adresine çevrilmeli.
