# AteşKes — Ay 6 Raporu: Final Model, Doğrulama, Sınırlılıklar (Sultan)

Plan: Hafta 21-24, Sultan'ın final teslimi: **son model + doğrulama raporu + model sınırlılıkları**.

| Hafta | Plan maddesi | Teslim |
|---|---|---|
| 21 | Model dosyalarını ve eğitim hattını düzenle; sürüm, veri seti ve özellikleri kayda al; güçlü ve zayıf yönleri yaz | `calistir.py` (tek komutla tüm hat), `MODEL_KARTI.md`, `modeller/risk_model_v1.json` |
| 22 | Canlı model servisini örnek isteklerle kontrol et; model boyutu ve çıkarım süresi | `dogrulama.py` bölüm 1-2: 13 istekte **0 beklenmeyen hata**; 45 KB, tek hücre ~2.5 ms |
| 23 | Model yaklaşımı, veri, metrik ve sınırlılıkları sunum diliyle hazırla; örnek olaylarda karar mantığı | `SUNUM_NOTLARI.md` (10 slayt + soru-cevap), `dogrulama.py` bölüm 3 |
| 24 | Son modeli pilot senaryolarla doğrula; eğim, yükseklik, rüzgar ve risk ilişkisini tekrar kontrol et; sınırlılıklar ve sonraki aşama | `dogrulama.py` bölüm 4-5, bu rapor |

Ayrıntılı çıktı: `veri/model/dogrulama_raporu.md` (`python dogrulama.py` ile yeniden üretilir).

## 1. Doğrulamada bulunan sorun ve düzeltmesi

Hafta 24'teki fiziksel tutarlılık kontrolü, ilk modelin **ters ilişkiler** öğrendiğini gösterdi. Diğer her şey
sabitken sıcaklık 21 °C'den 37 °C'ye çıkınca risk %20 **düşüyordu**; kuraklık kodu (DC) için de aynısı geçerliydi.
Sebep: 5 yılda yalnızca ~200 yangın var ve birbirine çok bağlı hava değişkenleri (sıcaklık, FWI, DC, ISI)
arasında model gürültüyü ezberliyordu.

**Düzeltme:** modele monoton kısıtlar verildi (sıcaklık, rüzgar, yağışsız gün ve FWI bileşenleri riski azaltamaz;
nem ve yağış artıramaz). Kısıtlı ve kısıtsız modeller test yılı görülmeden, ileri-zincirli doğrulamada karşılaştırıldı:

| | Doğrulama ROC-AUC | Doğrulama PR-AUC | Test ROC-AUC | Test Lift@%10 |
|---|---|---|---|---|
| Kısıtsız | 0.755 | 0.0039 | 0.741 | 3.7× |
| **Kısıtlı (final)** | **0.758** | **0.0041** | 0.731 | **4.3×** |

Kısıtlı model doğrulamada daha iyi olduğu için seçildi. Test yılında yakalanan yangın oranı %37'den **%43'e** çıktı.
Ters ilişki kalmadı: kontrol tablosunda her özellik ya beklenen yönde ya da nötr.

## 2. Final model özeti

- 2024 test yılında ROC-AUC **0.73**. En riskli %10'a alarm verildiğinde yangınların **%43'ü** yakalanıyor
  (rastgele seçim %10, eski kural skoru %17, FWI tek başına %33).
- Kalibre: tahmin edilen ve gerçekleşen oranlar 5 kovada örtüşüyor.
- 45 KB; tüm Muğla (208 hücre) 3 ms'de hesaplanıyor. Canlı hava isteği ~1-2 sn sürüyor ve 3 saat önbellekte tutuluyor.
- Ayrıntı: `MODEL_KARTI.md`.

## 3. Gerçek olaylar (model olay yılını hiç görmeden)

| Olay | Eğitim | Hücrenin sırası (208 hücre içinde) | Yorum |
|---|---|---|---|
| Marmaris Bördübet, 22.06.2022 | 2019-2021 | **29.** (en riskli %14) | Rüzgar ve FWI normalin çok üstündeydi; model doğru yere işaret etti |
| Marmaris Hisarönü, 29.07.2021 | 2019-2020 | 124. (%60) | Bölge geneli aşırı riskliydi (FWI 61, 48 gün yağışsız) ama 2 yıllık veri hücreleri ayırt etmeye yetmedi. Az verinin dürüst bir örneği |

## 4. Eğim, yükseklik, rüzgar ve risk ilişkisi

- **Nem ↓ ve FWI ↑ → risk ↑**: beklendiği gibi, en güçlü ve tutarlı etkiler.
- **Yükseklik ↑ → risk ↓** (65 m: 1.08×, 1277 m: 0.30×). Muğla'da yangınlar kıyıdaki kızılçam kuşağında yoğunlaşıyor;
  yüksek kesimler serin ve nemli.
- **Eğim:** risk modelinde zayıf, hatta hafif negatif etki var (dik hücreler genelde yüksek ve insan erişimi az).
  Bu bir çelişki değil: eğim yangının **çıkmasını** değil **yayılmasını** etkiler. Bu yüzden sistemde eğim
  yayılım modelinde (McArthur, her 10°'de ~2×) ve rota motorunda (araç eğim sınırları) kullanılıyor.
- **Rüzgar:** günlük ortalama/maksimum rüzgarın tek başına etkisi küçük; etkisi ISI/FWI üzerinden taşınıyor.
  Bördübet olayında ise riski en çok yükselten etken rüzgardı.

## 5. Pilot senaryolar (final)

| Senaryo | ACİL / HAZIRLIK / İZLE | Müdahale | Süre |
|---|---|---|---|
| Düşük risk | 0 / 0 / 0 | Armutalan, 7.4 km / 8.8 dk | 0.7 sn |
| Yüksek risk | 1 / 11 / 84 | İçmeler, 16.8 km / 26.7 dk | 1.3 sn |
| Hızlı yayılım, dik arazi | 0 / 15 / 91 | İçmeler, 10.9 km / 20.4 dk | 1.1 sn |
| Dinamik rüzgar dönüşü | önce 1/11/84 → sonra 5/3/11 | yeniden planlandı | 2.6 sn |

## 6. Sınırlılıklar

1. **İnsan faktörü yok.** Model havanın ve arazinin elverişliliğini öğreniyor; tutuşturan kaynağı (yol, yerleşim,
   piknik, anız yakma) bilmiyor. Yanlış alarmların ana nedeni bu.
2. **Az olay.** 5 yılda ~250 yangın. Tekil olaylarda sıralama değişken, metriklerin güven aralığı geniş (test yılında 46 yangın).
3. **Hava çözünürlüğü ~25 km.** Vadi rüzgarı ve yerel nem görünmüyor.
4. **Etiket = uydu tespiti.** Küçük, kısa ya da bulut altındaki yangınlar kaçabilir; tarımsal yakma yangın gibi görünebilir.
5. **Statik bitki örtüsü** (WorldCover 2021). Yanan alanlar güncellenmiyor.
6. **Kapsam:** risk modeli Muğla Mayıs-Ekim; rota ve tahliye Marmaris pilotu. Kapsam dışında sistem kural tabanlı
   skora geçer ve bunu yanıtta yazar.
7. **Rota ağırlıkları politika tercihi** (tehdit cezası, araç eğim sınırları). Saha ekipleriyle kalibre edilmedi;
   duyarlılık analizi `veri/senaryolar/duyarlilik_performans.json` içinde.

## 7. Sonraki aşama (öncelik sırasıyla)

1. **İnsan faktörü özellikleri:** OSM'den yola/yerleşime uzaklık, nüfus yoğunluğu, hafta sonu ve bayram etkisi.
   Beklenen kazanç: yanlış alarmların azalması.
2. **Sentinel-2 NDVI/NDMI:** 5 günlük yakıt kuruluğu ve yanmış alanların güncellenmesi (Göktürk erişimi açılırsa aynı sütuna girer).
3. **Daha fazla veri:** 2012'den itibaren VIIRS arşivi ve komşu iller (Antalya, Aydın, İzmir) → olay sayısı 3-4 kat.
4. **Saatlik tahmin ve yerel rüzgar** (Open-Meteo saatlik, ileride WRF).
5. **OGM/AFAD ile kalibrasyon:** rota ağırlıkları, araç profilleri, tahliye süreleri.
6. **Türkiye geneli:** `veri_seti.BBOX` il il değiştirilip aynı hatla yeniden eğitim; rota için her il için yol ağı kopyası.

## 8. Çalıştırma

```bash
cd data-processing
python calistir.py          # tüm hat (önbellekle ~1-2 dk; ilk sefer ~15-20 dk)
python calistir.py --hizli  # ağ gerektirmeyen adımlar
```
