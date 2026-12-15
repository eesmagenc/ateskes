# AteşKes — Ay 4-5 Raporu (Sultan: Veri İşleme & Model)

Rota zekâsı, tahliye önceliklendirmesi, dinamik rota, pilot senaryolar, performans.
> Eksik kalan Ay 2-3 işleri (veri standardı, kalite, FWI, arazi örtüsü, risk modeli v1) sonradan tamamlandı: **`AY2_AY3_RAPOR.md`**.
> Arazi örtüsü eklendiği için bu rapordaki senaryo sayıları güncel `veri/senaryolar/ozet.md` ile farklılık gösterebilir.

Tüm sayılar `python senaryolar.py` çıktısından (`veri/senaryolar/ozet.md`) alınmıştır ve tekrar üretilebilir.

## 1. Özet

| Planlanan (6 Aylık Plan) | Durum | Nerede |
|---|---|---|
| H13 — OSM yol ağını graph'a dönüştürme, erişilebilirlik katsayıları | ✅ Gerçek Marmaris ağı: 21.888 düğüm, 45.187 yönlü kenar | `yol_agi.py`, `rota.py` (ARAC_PROFILLERI) |
| H13 — Eğim/yol tipi ilişkisi | ✅ Her kenarda işaretli yol eğimi (%), DEM'den | `dem.py`, `yol_agi.egimleri_hesapla` |
| H14 — A* cost fonksiyonu, sensitivity testi, dik vs güvenli yol | ✅ Yeni maliyet modeli + 12 denemelik duyarlılık tablosu | `rota.py`, `senaryolar.duyarlilik_analizi` |
| H14 — "Alternatif rota neden seçilmedi" açıklaması | ✅ Türkçe gerekçe metni (backend döndürüyor) | `rota.rotalari_karsilastir` |
| H15 — Risk × Priority, kritik alan karşılaştırması | ✅ Tahliye listesi: tehdit × öncelik + **güvenlik payı (dk)** | `tahliye.py` |
| H16 — Rüzgar/risk değişince rota yeniden hesaplama, 3+ senaryo | ✅ `rotayi_yeniden_degerlendir` + dinamik senaryo | `rota.py`, `senaryolar.py` |
| H17 — Model çıktısını rota motoruna aktarma | ✅ Yayılım → tehdit alanı → rota/tahliye | `yayilim.py` |
| H18 — Inference süresi, gereksiz hesap azaltma, fallback | ✅ Tahliye listesi 8 sn → 0,5 sn; internetsiz snapshot | `rota.guvenli_bolge_agaci`, `veri/pilot_marmaris/` |
| H19 — 3+ tekrarlanabilir pilot senaryo, beklenen davranış | ✅ 4 senaryo + otomatik testler | `senaryolar.py`, `tests/test_pilot_senaryolar.py` |
| H20 — Sınırlılıklar, 2. aşama listesi | ✅ Bu raporun 6-7. bölümleri | — |
| Backend entegrasyonu | ✅ 7 yeni endpoint (main.py'ye 2 satır eklendi) | `backend/rota_api.py` |

Testler: **31/31 geçiyor** (`python -m pytest tests -q`, ~10 sn, internet gerekmez).

## 2. Önceki formüllerde düzeltilenler (`hesaplamalar.py`)

Fonksiyon isimleri ve imzaları **değişmedi**; `main.py` aynı şekilde çağırmaya devam ediyor.

| Fonksiyon | Sorun | Düzeltme |
|---|---|---|
| `risk_skoru` | Ham değerler (°C, km/s, %, °) toplanıyordu → skor pratikte hiç 0,35'i geçmiyordu (40°C, 50 km/s, %10 nem, 30° → 0,31). Haritada hiç "kritik" çıkmıyordu. | Her faktör kendi fiziksel aralığında 0-1'e normalize, ağırlıklar toplamı 1. Aynı koşul artık 0,97. |
| `egim_hesapla` | `max(|merkez − komşu|)/100` standart değil; boylam ofseti (0,0009°) Muğla'da 100 m değil ~80 m. | CBS'deki merkezi fark yöntemi + enlem düzeltmesi (`lat=` parametresi, main.py artık geçiyor). |
| `egim_yonu_belirle` | "En yüksek komşu" (4 yön). | Gerçek gradyan yönü, 8 yön; düz arazide `"duz"`. Eski 4 yönlü DB değerleri hâlâ geçerli. |
| `yayilma_hizi_belirle` | Toplamsal puan: düz arazide "hızlı" için ~100 km/s rüzgar gerekiyordu. | Çarpımsal: rüzgar `exp(0,05039·W)` (Kanada FWI/ISI rüzgar fonksiyonu), eğim her ~10°'de ×2 (McArthur), 20°'de sabitlenir. |
| `cost_hesapla` | `− Öncelik` maliyeti negatif yapabiliyordu → A* doğruluğu bozulur; birimler karışık; mesafe ve zaman iki kez. | **Eski** olarak bırakıldı (Hafta 3 notebook'u için); yeni model `rota.py`'de. |

## 3. Yeni rota motoru (`rota.py`)

```
süre    = uzunluk / hız(yol tipi, eğim, araç)
maliyet = süre × erişilebilirlik(yol tipi)
               × (1 + 6 · tehdit)                         ← aktif yangın tehdidi
               × (1 + 0,5 · max(0, |eğim| − 10) / 10)       ← dik yol güvenlik payı
               × (1 + 1,0 · max(0, |eğim| − araç sınırı))  ← sınır üstü ağır ceza
tehdit ≥ 0,6  veya  |eğim| > kapatma eğimi  →  yol KAPALI
```

* **Birim tek: saniye.** "Bu rota 4 dk daha uzun ama yangın bölgesine girmiyor" diye doğrudan anlatılabilir.
* **Her çarpan ≥ 1** → maliyet hep pozitif → A* en iyi rotayı garanti eder.
* **Sezgi (heuristic):** kuş uçuşu mesafe / aracın en yüksek hızı. Hiçbir zaman fazla tahmin etmez (admissible). Testte A* ile Dijkstra'nın maliyeti her durumda **birebir aynı**.
* **Öncelik maliyete girmez.** Öncelik bir yolun değil hedefin özelliği; tahliye sırasını belirler.
* **Araç profilleri:** `itfaiye` (ağır arazöz: sınır %25, kapatma %32) ve `tahliye` (binek: %30 / %38). Hız ve orman yolu erişilebilirlik katsayıları profil bazında.
* **Müdahale yönü:** İtfaiye yangına baş (rüzgar altı) tarafından değil, en yavaş yayıldığı arka/kanat tarafından yaklaştırılır.

### Yol eğimi neden ayrı bir iş?
DEM 30 m çözünürlüklü; OSM kenarlarının çoğu 5-30 m. "Uç noktalar farkı / uzunluk" yöntemi sahte dik yokuşlar üretiyordu: 2 m gürültü / 10 m = %20. `egimleri_hesapla` her kenarın ileri ve gerisindeki ~60 m'lik yol parçasının ortalama yüksekliğini kullanıyor. Sabit eğimli yolda sonuç tam doğru, gürültü ise bastırılıyor. %35'in üstündeki kenarların oranı %1,8'den %0,7'ye indi.

### DEM kaynağı (`dem.py`)
AWS Terrain Tiles (SRTM tabanlı, ücretsiz, anahtarsız). Open-Topo-Data ile karşılaştırıldığında 5 noktada fark 0-8 m. Nokta-bazlı API'nin limitleri (1 istek/sn, 1000/gün) bir yol ağı için yetersiz kaldığı için raster kullanıldı (planda Ay 2 Hafta 7 hedefi).
Not: Plandaki örnek nokta (36,85; 28,27) Marmaris koyunda, yani **denizde** (yükseklik 0 m).

## 4. Yayılım → tehdit modeli (`yayilim.py`)

* **Baz hız R0 (m/sa):** Rüzgarsız düz arazide, yalnızca yakıt kuruluğuna (sıcaklık + nem) bağlı; 100-500 m/sa.
* **Yön çarpanı:** Rüzgar ve eğim etkileri, baş yönde tam, arka yönde 1 olacak şekilde eliptik uygulanır; toplam çarpanın tavanı ×10.
* **Tehdit:** `tehdit(p) = exp(−d / (hız(yön) · 1 sa))`; birden fazla yangın 1 − Π(1 − tᵢ) ile birleşir.
* **Yangın varış süresi:** `d / hız(yön)`. Tahliye güvenlik payı bundan hesaplanır.
* **İlk sürümde bulunan hata:** v1'de rüzgar ve eğim hem R0'a (risk üzerinden) hem yön çarpanına giriyordu. Hızlı senaryoda 12,5 km/sa gibi fiziksel olmayan bir hız çıktı. Düzeltildi: aynı senaryo artık 4,5 km/sa.

## 5. Pilot senaryo sonuçları (Marmaris)

| Senaryo | Yangın | Baş yönü hızı | ACİL / HAZIRLIK / İZLE | Müdahale | Hesap |
|---|---|---|---|---|---|
| `dusuk_risk` | 24°C, %55, 8 km/s | 405 m/sa | 0 / 0 / 0 | Armutalan → 7,4 km, 9 dk (en kısa rotayla aynı) | 0,5 sn |
| `yuksek_risk` | 38°C, %18, 35 km/s KB | 2,8 km/sa → GD | 3 / 121 / 31 | Armutalan → 5,0 km, 12 dk; en kısa rotada %28 yokuş var | 1,0 sn |
| `hizli_yayilim_dik` | 36°C, %22, 30 km/s yokuş yukarı | 4,5 km/sa | 1 / 139 / 6 | İçmeler → 10,9 km; en kısa rotada %34 yokuş, 5,1 km orman yolu | 0,8 sn |
| `dinamik_ruzgar_donusu` | yuksek_risk + 1 sa sonra GB rüzgarı 45 km/s + sıçrama yangını | — | 3/121/31 → **7/13/30** | Eski rota yeniden değerlendirildi; 38 alanın durumu değişti | 0,8 sn |

Yüksek risk senaryosunda ilk 3 ACİL kayıt: bir okul (güvenlik payı 6 dk), Marmaris Devlet Hastanesi (9 dk) ve Yeşilbelde köyü (8 dk). HAZIRLIK listesindeki 121 alanın çoğu otel. Marmaris'te 195 otel var ve turistler bölgeyi bilmiyor; bu yüzden otellere 0,8 öncelik verildi.

Her senaryonun GeoJSON'u (`veri/senaryolar/*.geojson`) haritada doğrudan açılabilir. İçinde yangın noktası, 1 ve 3 saatlik tahmini çevre, reddedilen en kısa rota, müdahale rotası, kritik alanlar ve ilk 5 tahliye rotası var.

### Duyarlılık analizi — asıl bulgular
1. **Sert eğim sınırı kırılgandı.** İlk sürümde itfaiye, DEM'de %25,1 ölçülen *tek* bir segment yüzünden (sınır %25) 14,3 km dolaşıyordu. Sınır kapatılınca rota 3 km'ye iniyordu. 30 m DEM'in yol eğimi belirsizliği birkaç puan olduğu için çözüm şöyle oldu: sınırın hemen üstü ağır cezalanıyor, yalnızca açıkça geçilemeyen eğimler (%32+) kapatılıyor. Aynı senaryoda rota artık 5 km.
2. **Ağırlıklar bir politika kararı.** Tehdit ağırlığı 6'dan 12'ye çıkınca sistem diğer istasyona geçiyor: 5 km / 12 dk yerine 16,8 km / 27 dk. Buna karşılık tehditli bölgede geçen yol 5,0 km'den 1,7 km'ye iniyor. "Hızlı mı, güvenli mi" sorusunu algoritma tek başına yanıtlamamalı. API alternatif istasyonları da döndürüyor; arayüz ikisini birlikte gösterebilir. Varsayılan ağırlık bir uzmanla (OGM/itfaiye) birlikte belirlenmeli; bu, Ay 4'teki saha doğrulamasına iyi bir soru.

### Performans (21.888 düğüm)
* Graf yükleme 0,3 sn, tek rota 120-250 ms.
* A*, Dijkstra'ya göre %4-22 daha az düğüm genişletiyor ama süreler benzer. Bunun sebebi sezginin temkinli olması (60 km/sa). İl ölçeğine çıkıldığında ALT/landmark sezgisi ya da 2 dereceli düğümleri birleştirerek graf sadeleştirme gerekecek.
* Tahliye listesi: 155 alan için ayrı ayrı Dijkstra **8 sn** sürüyordu. Bütün güvenli noktalardan tek bir **ters Dijkstra** ile **0,5 sn**'ye indi; sonuçlar birebir aynı (15 alanda doğrulandı).

## 6. Sınırlılıklar (jüri soracaktır)

1. **Yakıt/bitki örtüsü yok.** Tehdit elipsi denize ve şehir merkezine de aynı hızla yayılıyor. En önemli eksik bu. Çözüm: ESA WorldCover veya CORINE arazi örtüsü ile yakıt çarpanı (su ve yerleşim ≈ 0, çam ormanı = 1).
2. **Yayılım modeli kalibre edilmedi.** Katsayılar literatürdeki pratik kurallardan geliyor. 2021 Temmuz-Ağustos Muğla yangınlarının FIRMS tespitleri ve o günlerin Open-Meteo arşiviyle bir geri test yapılmalı.
3. **Spotting (kıvılcım sıçraması)** yalnızca senaryoda elle ekleniyor, modelde yok.
4. **Yol eğimi** 30 m DEM'den geliyor, yaklaşık ±3-5 puan belirsizlik var. Köprü ve tüneller ayrıca işlenmiyor.
5. **OSM eksik:** Pilotta yalnızca 2 itfaiye, 1 toplanma alanı ve 1 köy var. OGM orman ekipleri, su ikmal noktaları ve gözetleme kuleleri OSM'de yok. AFAD toplanma alanları kurum verisiyle tamamlanmalı.
6. **Araç hızları ve hazırlık süreleri varsayım.** İtfaiye ve AFAD'dan gerçek değerler alınmalı.
7. **Yalnızca Marmaris pilot grafı yüklü.** Başka bölge için `PILOT_BOLGELER`'e bbox eklenip `pilot_veri_hazirla.py` çalıştırılmalı.
8. **Overpass:** `overpass-api.de` bu bilgisayarın IP'sini kalıcı olarak engelledi. Backend'in canlı `/yollar` ve kritik alan sorguları bu ağdan çalışmayacak. Snapshot dosyaları bu yüzden repoda.

## 7. Sonraki aşama (Ay 6 ve sonrası) — öncelik sırasıyla
1. Arazi örtüsü → yakıt çarpanı (sınırlılık 1).
2. 2021 Marmaris geri testi; ROC-AUC ve varış süresi hatası raporu (sınırlılık 2).
3. Risk formülünü FWI'ya bağlama: Open-Meteo'nun günlük arşivinden FFMC/DMC/DC → ISI/FWI.
4. Ağırlıkların uzman görüşüyle belirlenmesi; arayüzde "hızlı / güvenli" seçeneği.
5. İl ölçeği: graf sadeleştirme + ALT sezgisi.

## 8. Ekip için notlar

**Esma (backend):**
* `backend/rota_api.py` eklendi; `main.py`'de yalnızca 2 satır (import + `include_router`) ve `egim_hesapla(..., lat=lat)` değişti.
* Kök `requirements.txt`'ye `networkx` eklendi (dosyanın UTF-16 kodlaması ve CRLF satır sonları korundu).
* Yeni endpoint'ler: `/pilot`, `/senaryolar`, `/senaryolar/{id}`, `/rota`, `/tahliye`, `/mudahale`, `/tehdit-izgarasi`. Hepsi Swagger'da (`/docs`), "Rota & Tahliye (Sultan)" başlığı altında.
* `?senaryo=` verilmezse pilot bbox'taki DB kayıtları (FIRMS) kullanılır; kayıt yoksa 404 ve açıklayıcı mesaj döner.
* `egim_yonu` artık 8 yön + `"duz"` alabilir.
* Overpass engeli (bkz. 6.8): `/yollar` canlıda çalışmayabilir; snapshot'tan servis etmeyi düşünelim.

**Sudenur (frontend):**
* ⚠️ `app.js` 185. satır: `bolgeleriHaritayaYukle(veri)` yanıtın tamamını alıyor, ama backend `{toplam_nokta, veri: [...]}` döndürüyor. `.map` hata veriyor ve `catch` sessizce mock veriye düşüyor. Yani **harita gerçek veriyi muhtemelen hiç göstermedi.** Çözüm: `bolgeleriHaritayaYukle(veri.veri)`.
* Elle yazılmış `onerilenRota` yerine `/mudahale?senaryo=...` ya da `/rota?...` kullanılabilir. Hepsi GeoJSON `Feature` döndürüyor; `properties.aciklama` "neden bu rota" paneli için hazır.
* `/senaryolar/{id}` tek çağrıda bütün katmanları veriyor; her özellikte `properties.katman` var: `yangin`, `tahmini_cevre`, `rota_mudahale`, `rota_en_kisa_reddedilen`, `kritik_alan`, `rota_tahliye`. Bu, senaryo seçici (H19) için birebir uygun.
* `/tehdit-izgarasi` ısı haritası için `[lat, lon, tehdit]` listesi döndürüyor; `L.heatLayer` doğrudan kullanabilir.
* `/tahliye` → tahliye öncelik tablosu (H15): `durum` (ACIL/HAZIRLIK/IZLE), `guvenlik_payi_dk` ve `aciklama` alanları var.

## 9. Çalıştırma
```bash
cd data-processing
pip install -r requirements.txt
python -m pytest tests -q            # 31 test, internetsiz
python senaryolar.py                 # tüm senaryolar → veri/senaryolar/
python pilot_veri_hazirla.py marmaris --yenile   # pilot veriyi yeniden indir (Overpass gerekir)
cd ../backend && uvicorn main:app --reload        # /docs → "Rota & Tahliye (Sultan)"
```
