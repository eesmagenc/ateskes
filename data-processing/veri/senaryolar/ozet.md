# AteşKes — Senaryo sonuçları (otomatik üretildi: `python senaryolar.py`)

## Düşük risk — sakin hava, şehirden uzak küçük yangın  (`dusuk_risk`)

**Beklenen:** Az sayıda kritik alan etkilenir, ACİL kayıt olmaz; müdahale rotası en kısa rotaya yakın.

- Yangın: Kuzeydoğu sırtları — risk 0.294, eğim 3.0°, rüzgar 8 km/s 200°'den; baş yönü 20° (401 m/sa), arka 292 m/sa
- Tahliye: {'ACIL': 0, 'HAZIRLIK': 0, 'IZLE': 0}
- Müdahale: Armutalan İtfaiye → yangının 260° yönündeki (rüzgar üstü/arka) tarafına 7.4 km, ~9 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - Önerilen rota en kısa rotayla aynı: yol üzerinde yangın tehdidi veya aşırı eğim yok.

Hesap süresi: 0.62 sn

## Yüksek risk — sıcak/kuru meltem, rüzgar yangını Armutalan'a doğru itiyor  (`yuksek_risk`)

**Beklenen:** Rüzgar altındaki (GD) oteller, okullar ve hastaneler ACİL/HAZIRLIK listesine girer; itfaiye yangına baş (GD) yönünden değil batı/kuzeybatı tarafından yaklaşır; en kısa rota dik yokuş nedeniyle reddedilir.

- Yangın: Armutalan kuzeybatı yamaçları — risk 0.803, eğim 18.6°, rüzgar 35 km/s 315°'den; baş yönü 135° (2785 m/sa), arka 1461 m/sa
- Tahliye: {'ACIL': 1, 'HAZIRLIK': 11, 'IZLE': 84}
- Müdahale: İçmeler İtfaiye Müdürlüğü → yangının 260° yönündeki (rüzgar üstü/arka) tarafına 16.8 km, ~27 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - En kısa rotada %30 eğimli yokuş var (itfaiye aracı sınırı %25).
  - En kısa rota 4.8 km orman yolu kullanıyor; önerilen 0.0 km.
  - Önerilen rota 7.1 km daha uzun ama 0.8 dk daha hızlı (en kısa rota yavaş/dik yollardan geçiyor).

| sira | isim | tip | durum | tehdit | tahliye_skoru | yangin_varis_dk | tahliye_dk | guvenlik_payi_dk | guvenlik_payi_kotu_dk |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Yeşilbelde | koy | ACIL | 0.424 | 0.297 | 50.8 | 9.2 | 11.7 | -1.5 |
| 2 | isimsiz | kamp | HAZIRLIK | 0.468 | 0.398 | 44.7 | 5.6 | 24.1 | 12.5 |
| 3 | isimsiz | okul | HAZIRLIK | 0.298 | 0.269 | 69.5 | 3.9 | 40.6 | 22.6 |
| 4 | Seray Club | otel | HAZIRLIK | 0.285 | 0.228 | 77.6 | 5.2 | 42.4 | 22.3 |
| 5 | Özel İzmir Türk Koleji | okul | HAZIRLIK | 0.241 | 0.217 | 88.7 | 6.5 | 57.2 | 34.2 |
| 6 | Marmaris Devlet Hastanesi | hastane | HAZIRLIK | 0.172 | 0.172 | 127.7 | 3.1 | 79.7 | 46.5 |
| 7 | Nurettin Gençalioğlu Anadolu Lisesi | okul | HAZIRLIK | 0.187 | 0.168 | 104.7 | 5.4 | 74.3 | 47.1 |
| 8 | Marmaris Devlet Hastanesi | hastane | HAZIRLIK | 0.16 | 0.16 | 132.8 | 3.3 | 84.6 | 50.1 |

Hesap süresi: 0.91 sn

## Hızlı yayılım + dik arazi — rüzgar yokuş yukarı esiyor  (`hizli_yayilim_dik`)

**Beklenen:** Yayılma hızı 'hizli'; itfaiye rotası %25'ten dik orman yollarını kullanmaz.

- Yangın: İçmeler batı vadisi — risk 0.772, eğim 23.7°, rüzgar 30 km/s 187°'den; baş yönü 0° (4518 m/sa), arka 452 m/sa
- Tahliye: {'ACIL': 0, 'HAZIRLIK': 15, 'IZLE': 91}
- Müdahale: İçmeler İtfaiye Müdürlüğü → yangının 185° yönündeki (rüzgar üstü/arka) tarafına 10.9 km, ~20 dk. Baş (rüzgar altı) yönünden yaklaşılmıyor.
  - En kısa rotada %34 eğimli yokuş var (itfaiye aracı sınırı %25).
  - En kısa rota 5.1 km orman yolu kullanıyor; önerilen 1.0 km.
  - Önerilen rota 4.5 km daha uzun ama 1.0 dk daha hızlı (en kısa rota yavaş/dik yollardan geçiyor).

| sira | isim | tip | durum | tehdit | tahliye_skoru | yangin_varis_dk | tahliye_dk | guvenlik_payi_dk | guvenlik_payi_kotu_dk |
|---|---|---|---|---|---|---|---|---|---|
| 1 | isimsiz | kamp | HAZIRLIK | 0.346 | 0.294 | 63.8 | 5.4 | 43.5 | 26.9 |
| 2 | Seray Club | otel | HAZIRLIK | 0.32 | 0.256 | 68.6 | 4.9 | 33.7 | 15.9 |
| 3 | Green Nature Resort & Spa Otel | otel | HAZIRLIK | 0.237 | 0.19 | 92.5 | 3.0 | 59.5 | 35.5 |
| 4 | isimsiz | okul | HAZIRLIK | 0.17 | 0.153 | 126.5 | 3.7 | 97.7 | 64.9 |
| 5 | Yeşilbelde | koy | HAZIRLIK | 0.213 | 0.149 | 94.8 | 27.0 | 37.8 | 13.2 |
| 6 | Grand Cettia Hotel | otel | HAZIRLIK | 0.184 | 0.147 | 120.2 | 3.9 | 86.3 | 55.1 |
| 7 | Club Cettia Resort | otel | HAZIRLIK | 0.183 | 0.146 | 120.8 | 3.8 | 87.0 | 55.7 |
| 8 | Pineta Park Deluxe | otel | HAZIRLIK | 0.181 | 0.144 | 120.5 | 3.2 | 87.3 | 56.0 |

Hesap süresi: 0.81 sn

## Dinamik — 1 saat sonra rüzgar güneybatıya döner ve sıçrama (spot) yangını çıkar  (`dinamik_ruzgar_donusu`)

**Beklenen:** Önceki müdahale/tahliye rotaları yeniden değerlendirilir; kesilen/değişen rota nedeniyle raporlanır.

- Önce: {'ACIL': 1, 'HAZIRLIK': 11, 'IZLE': 84}  →  Sonra: {'ACIL': 5, 'HAZIRLIK': 3, 'IZLE': 11}
- Eski müdahale rotası: **degisti** — Eski rota hâlâ açık ama tehdit arttı (en yüksek %39); daha güvenli alternatif var (16.8 km, 27 dk).
- Durumu değişen alan sayısı: 6
- Yeniden hesaplama süresi: 0.84 sn

## Duyarlılık analizi (yuksek_risk, müdahale rotası)

| deneme | istasyon | uzunluk_km | sure_dk | maks_tehdit | tehditli_m | maks_egim | dik_yol_m |
|---|---|---|---|---|---|---|---|
| temel | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_tehdit=0.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 4131 | 25.1 | 645 |
| w_tehdit=2.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 4131 | 25.1 | 645 |
| w_tehdit=12.0 | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_egim=0.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 4131 | 25.1 | 645 |
| w_egim=1.5 | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_sinir_ustu=0.0 | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| w_sinir_ustu=5.0 | Armutalan İtfaiye | 5.0 | 12.2 | 0.58 | 4131 | 25.1 | 645 |
| tehdit_esigi=0.4 | İçmeler İtfaiye Müdürlüğü | 18.39 | 36.3 | 0.39 | 888 | 26.6 | 1384 |
| tehdit_esigi=0.8 | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| tehdit_esigi=1.01 | İçmeler İtfaiye Müdürlüğü | 16.79 | 26.6 | 0.58 | 1652 | 26.6 | 959 |
| egim_siniri=kapali | Armutalan İtfaiye | 9.38 | 13.0 | 0.58 | 3755 | 32.3 | 1036 |

## Performans

Graf: 21888 düğüm, 45187 kenar. Yükleme 0.27 sn, motor hazırlama 0.06 sn, tam tahliye listesi 0.42 sn.

| algoritma | bulundu | uzunluk_km | genisletilen | ms | maliyet |
|---|---|---|---|---|---|
| A* | True | 16.9 | 17565 | 291 | 64.297 |
| Dijkstra | True | 16.9 | 18205 | 330 | 64.297 |
| A* | True | 9.3 | 6908 | 129 | 19.356 |
| Dijkstra | True | 9.3 | 8554 | 141 | 19.356 |
| A* | True | 12.7 | 9268 | 171 | 27.32 |
| Dijkstra | True | 12.7 | 11430 | 190 | 27.32 |
| A* | True | 9.5 | 6780 | 125 | 20.246 |
| Dijkstra | True | 9.5 | 8877 | 181 | 20.246 |
