# AteşKes — Senaryo sonuçları (otomatik üretildi: `python senaryolar.py`)

## Düşük risk — sakin hava, şehirden uzak küçük yangın  (`dusuk_risk`)

**Beklenen:** Az sayıda kritik alan etkilenir, ACİL kayıt olmaz; müdahale rotası en kısa rotaya yakın.

- Yangın: Kuzeydoğu sırtları — risk 0.294, eğim 3.0°, rüzgar 8 km/s 200°'den; baş yönü 20° (405 m/sa), arka 295 m/sa
- Tahliye: {'ACIL': 0, 'HAZIRLIK': 0, 'IZLE': 0}
- Müdahale: Armutalan İtfaiye → yangının 260° yönündeki (rüzgar üstü/arka) tarafına 7.4 km, ~9 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - Önerilen rota en kısa rotayla aynı: yol üzerinde yangın tehdidi veya aşırı eğim yok.

Hesap süresi: 0.51 sn

## Yüksek risk — sıcak/kuru meltem, rüzgar yangını Armutalan'a doğru itiyor  (`yuksek_risk`)

**Beklenen:** Rüzgar altındaki (GD) oteller, okullar ve hastaneler ACİL/HAZIRLIK listesine girer; itfaiye yangına baş (GD) yönünden değil batı/kuzeybatı tarafından yaklaşır; en kısa rota dik yokuş nedeniyle reddedilir.

- Yangın: Armutalan kuzeybatı yamaçları — risk 0.803, eğim 18.6°, rüzgar 35 km/s 315°'den; baş yönü 135° (2785 m/sa), arka 1461 m/sa
- Tahliye: {'ACIL': 3, 'HAZIRLIK': 121, 'IZLE': 31}
- Müdahale: Armutalan İtfaiye → yangının 260° yönündeki (rüzgar üstü/arka) tarafına 5.0 km, ~12 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - En kısa rotada %28 eğimli yokuş var (itfaiye aracı sınırı %25).
  - En kısa rota 2.6 km orman yolu kullanıyor; önerilen 2.1 km.
  - Önerilen rota 0.8 km daha uzun ama 0.8 dk daha hızlı (en kısa rota yavaş/dik yollardan geçiyor).

| sira | isim | tip | durum | tehdit | tahliye_skoru | yangin_varis_dk | tahliye_dk | guvenlik_payi_dk |
|---|---|---|---|---|---|---|---|---|
| 1 | isimsiz | okul | ACIL | 0.503 | 0.452 | 41.3 | 10.6 | 5.7 |
| 2 | Marmaris Devlet Hastanesi | hastane | ACIL | 0.343 | 0.343 | 64.2 | 10.1 | 9.1 |
| 3 | Yeşilbelde | koy | ACIL | 0.452 | 0.316 | 47.7 | 9.3 | 8.3 |
| 4 | isimsiz | kamp | HAZIRLIK | 0.493 | 0.419 | 42.5 | 7.0 | 20.4 |
| 5 | Armutalanı Evrenpaşa İlkokulu | okul | HAZIRLIK | 0.418 | 0.376 | 52.4 | 9.7 | 17.6 |
| 6 | Özel Armutalan Polikliniği | saglik_ocagi | HAZIRLIK | 0.395 | 0.335 | 55.8 | 9.8 | 26.0 |
| 7 | Grand Panorama Hotel | otel | HAZIRLIK | 0.392 | 0.314 | 56.2 | 9.7 | 16.5 |
| 8 | Seray Club | otel | HAZIRLIK | 0.367 | 0.293 | 60.2 | 10.4 | 19.8 |

Hesap süresi: 0.97 sn

## Hızlı yayılım + dik arazi — rüzgar yokuş yukarı esiyor  (`hizli_yayilim_dik`)

**Beklenen:** Yayılma hızı 'hizli'; itfaiye rotası %25'ten dik orman yollarını kullanmaz.

- Yangın: İçmeler batı vadisi — risk 0.772, eğim 23.7°, rüzgar 30 km/s 187°'den; baş yönü 0° (4518 m/sa), arka 452 m/sa
- Tahliye: {'ACIL': 1, 'HAZIRLIK': 139, 'IZLE': 6}
- Müdahale: İçmeler İtfaiye Müdürlüğü → yangının 185° yönündeki (rüzgar üstü/arka) tarafına 10.9 km, ~20 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - En kısa rotada %34 eğimli yokuş var (itfaiye aracı sınırı %25).
  - En kısa rota 5.1 km orman yolu kullanıyor; önerilen 1.0 km.
  - Önerilen rota 4.5 km daha uzun ama 1.0 dk daha hızlı (en kısa rota yavaş/dik yollardan geçiyor).

| sira | isim | tip | durum | tehdit | tahliye_skoru | yangin_varis_dk | tahliye_dk | guvenlik_payi_dk |
|---|---|---|---|---|---|---|---|---|
| 1 | Seray Club | otel | ACIL | 0.412 | 0.329 | 53.2 | 9.7 | 13.6 |
| 2 | Armutalanı Evrenpaşa İlkokulu | okul | HAZIRLIK | 0.368 | 0.332 | 59.9 | 8.8 | 26.1 |
| 3 | Özel Armutalan Polikliniği | saglik_ocagi | HAZIRLIK | 0.382 | 0.325 | 57.7 | 7.3 | 30.4 |
| 4 | isimsiz | kamp | HAZIRLIK | 0.364 | 0.309 | 60.6 | 10.1 | 35.5 |
| 5 | The Park Marmaris | otel | HAZIRLIK | 0.385 | 0.308 | 57.2 | 6.4 | 20.8 |
| 6 | Grand Panorama Hotel | otel | HAZIRLIK | 0.383 | 0.306 | 57.7 | 7.3 | 20.4 |
| 7 | Club Cettia Resort | otel | HAZIRLIK | 0.369 | 0.295 | 59.8 | 5.6 | 24.2 |
| 8 | Grand Cettia Hotel | otel | HAZIRLIK | 0.364 | 0.291 | 60.6 | 5.5 | 25.1 |

Hesap süresi: 0.75 sn

## Dinamik — 1 saat sonra rüzgar güneybatıya döner ve sıçrama (spot) yangını çıkar  (`dinamik_ruzgar_donusu`)

**Beklenen:** Önceki müdahale/tahliye rotaları yeniden değerlendirilir; kesilen/değişen rota nedeniyle raporlanır.

- Önce: {'ACIL': 3, 'HAZIRLIK': 121, 'IZLE': 31}  →  Sonra: {'ACIL': 7, 'HAZIRLIK': 13, 'IZLE': 30}
- Eski müdahale rotası: **gecerli** — Koşullar değişti ama mevcut rota hâlâ en iyi seçenek.
- Durumu değişen alan sayısı: 38
- Yeniden hesaplama süresi: 0.77 sn

## Duyarlılık analizi (yuksek_risk, müdahale rotası)

| deneme | istasyon | uzunluk_km | sure_dk | maks_tehdit | tehditli_m | maks_egim | dik_yol_m |
|---|---|---|---|---|---|---|---|
| temel | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| w_tehdit=0.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| w_tehdit=2.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| w_tehdit=12.0 | İçmeler İtfaiye Müdürlüğü | 16.77 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_egim=0.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| w_egim=1.5 | İçmeler İtfaiye Müdürlüğü | 16.77 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_sinir_ustu=0.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| w_sinir_ustu=5.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| tehdit_esigi=0.4 | İçmeler İtfaiye Müdürlüğü | 18.3 | 36.2 | 0.4 | 821 | 26.6 | 1384 |
| tehdit_esigi=0.8 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| tehdit_esigi=1.01 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 5003 | 25.1 | 645 |
| egim_siniri=kapali | Armutalan İtfaiye | 9.38 | 13.0 | 0.58 | 4830 | 32.3 | 1036 |

## Performans

Graf: 21888 düğüm, 45187 kenar. Yükleme 0.29 sn, motor hazırlama 0.04 sn, tam tahliye listesi 0.51 sn.

| algoritma | bulundu | uzunluk_km | genisletilen | ms | maliyet |
|---|---|---|---|---|---|
| A* | True | 16.9 | 17259 | 250 | 70.109 |
| Dijkstra | True | 16.9 | 18066 | 238 | 70.109 |
| A* | True | 9.3 | 8267 | 122 | 28.211 |
| Dijkstra | True | 9.3 | 10064 | 144 | 28.211 |
| A* | True | 12.7 | 10137 | 175 | 35.383 |
| Dijkstra | True | 12.7 | 13082 | 194 | 35.383 |
| A* | True | 9.5 | 7072 | 124 | 27.956 |
| Dijkstra | True | 9.5 | 9059 | 122 | 27.956 |
