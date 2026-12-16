# Sunum notları — Model ve Rota Zekâsı (Sultan · Ay 6 · Hafta 23)

Pitch deck'e girecek, jüri diliyle yazılmış metinler. Her bölüm bir slayt. Sayıların hepsi repodaki raporlardan alındı
ve `python calistir.py` ile yeniden üretilebilir.

---

## Slayt 1 — Üç soru, üç model

AteşKes bir yangın anında üç soruya yanıt verir:

1. **Bugün nerede yangın çıkabilir?** Risk modeli (makine öğrenmesi, 5 yıllık uydu verisiyle eğitildi)
2. **Çıkarsa nereye, ne hızla gider?** Yayılım modeli (rüzgar, eğim ve bitki örtüsü)
3. **Kimi önce tahliye edelim, itfaiye hangi yoldan gitsin?** Eğime ve yangına duyarlı rota motoru

## Slayt 2 — Veri kaynakları (hepsi açık ve ücretsiz)

| Ne | Kaynak |
|---|---|
| Geçmiş ve canlı yangınlar | NASA FIRMS, VIIRS uydusu (375 m) |
| Hava: geçmiş 5 yıl ve canlı tahmin | Open-Meteo (Avrupa ERA5 verisi) |
| Yükseklik ve eğim | SRTM 30 m sayısal yükseklik modeli |
| Orman, maki, tarım, yerleşim | ESA WorldCover 10 m uydu haritası |
| Yollar, hastane, okul, otel, itfaiye | OpenStreetMap |

Göktürk erişimi araştırılıyor. Mimari kaynaktan bağımsız tasarlandı; yeni bir uydu verisi yalnızca bir özellik sütunu olarak eklenir.

## Slayt 3 — Risk modeli: nasıl öğrendi?

- Muğla, 2019-2024, yangın sezonları: **229 bin "bölge-gün"**, uydunun gördüğü **256 yeni yangın**.
- Her gün için 23 bilgi: sıcaklık, nem, rüzgar, kaç gündür yağmur yağmadığı, Kanada Yangın Hava İndeksi (FWI;
  Avrupa'da EFFIS'in de kullandığı standart), arazi eğimi, yükseklik, orman ve maki oranı.
- **Dürüst test:** model 2019-2023 ile eğitildi ve 2024'ü hiç görmeden tahmin etti.

## Slayt 4 — Sonuç: alarm bütçesi başına daha fazla yangın

> Bölgenin en riskli **%10'unu** işaretlediğimizde 2024 yangınlarının:
> - eski formülümüzle **%17'sini**,
> - uluslararası FWI indeksiyle **%33'ünü**,
> - **AteşKes risk modeliyle %43'ünü** yakalıyoruz. Rastgele seçime göre **4.3 kat** daha fazla.

Neden önemli: devriye, gözetleme kulesi ve ekip konuşlandırması sınırlı bir kaynak. Model bu kaynağın nereye
gideceğini veriyle belirler.

## Slayt 5 — Model nasıl karar veriyor? (gerçek olay)

**Marmaris Bördübet yangını, 22 Haziran 2022.** Model o günü hiç görmeden, yalnızca 2019-2021 verisiyle:

- Yangının çıktığı hücreyi bölgedeki 208 hücre içinde **en riskli %14'e** koydu.
- Gerekçesi: maksimum rüzgar 29.5 km/s (o ay normali 18), FWI 51.5 (normal 36), %75 orman örtüsü.
- "Rüzgar normal olsaydı risk belirgin şekilde düşük olurdu" — model, kararını hangi koşulun etkilediğini gösterebiliyor.

(Ayrıntı ve ikinci olay: `veri/model/dogrulama_raporu.md`)

## Slayt 6 — Yayılım ve eğim

- Yangın yokuş yukarı ve rüzgar yönünde hızlanır. Bunun için literatürdeki iki kuralı kullanıyoruz: rüzgar için
  Kanada ISI fonksiyonu, eğim için McArthur kuralı (her 10° eğim hızı yaklaşık 2 katına çıkarır).
- Bitki örtüsü yakıt olarak ağırlıklandırılır: deniz ve yerleşim yanmaz, maki ve kızılçam en hızlı yanar.
  Bu eklenince uyarı listesi (ACİL + HAZIRLIK) gerçekçi biçimde 124 alandan 12 alana indi.
- Belirsizlik saklanmaz: her tesis için **erken / beklenen / geç** varış süresi verilir, karar kötü senaryoya göre de kontrol edilir.

## Slayt 7 — Rota: en kısa yol her zaman en iyi yol değil

- İtfaiye aracı %25'in üzerindeki eğimde yavaşlar, %32'nin üzerinde geçemez. Tahliye aracı yangın alanına girmez.
- Motor her yol parçası için süre, eğim ve yangın tehdidini birlikte hesaplar (A*, 21.888 kavşaklık Marmaris ağında **~0.2 sn**).
- Örnek: yüksek risk senaryosunda en yakın istasyonun kısa yolu yanan ormandan geçtiği için sistem **daha uzak ama
  güvenli** bir istasyonu önerdi ve nedenini Türkçe açıkladı.
- Rüzgar dönünce rota yeniden değerlendirilir: "geçerli / değişti / kesildi".

## Slayt 8 — Tahliye önceliği

Hastane > huzurevi > okul > kamp/otel > köy: önce kimin, ne kadar süresi kaldığına göre sıralanır.
Her tesis için: yangının ulaşma süresi, tahliye süresi, **güvenlik payı** ve durum (ACİL / HAZIRLIK / İZLE).
Tüm bölge 0.5 saniyede hesaplanır.

## Slayt 9 — Sınırlılıklar (jüri sormadan söylüyoruz)

- Model yangının **çıkma** riskini öğrenir; tutuşturan kişiyi (insan faktörü) bilemez. Yüksek riskli günlerin çoğunda yangın çıkmaz.
- Hava verisi ~25 km çözünürlükte, vadi ölçeğindeki rüzgarı göremez.
- Model şu an Muğla'ya ve Mayıs-Ekim'e özel. Başka il ve mevsimde sistem kural tabanlı skora geçer ve bunu açıkça yazar.
- Rota ve tahliye şu an pilot bölge Marmaris için hazır. Başka bölge aynı kodla, yol ağı indirilerek eklenir.

## Slayt 10 — Sonraki aşama

1. **Sentinel-2 bitki kuruluğu** (NDVI/NDMI, 5 günde bir): yakıtın gerçek nemi, yanmış alanların güncellenmesi
2. **İnsan faktörü:** yola, yerleşime ve piknik alanına yakınlık, tatil yoğunluğu (yanlış alarmların ana nedeni)
3. **Saatlik tahmin** ve yerel ölçekli rüzgar
4. **OGM ve AFAD ile kalibrasyon:** rota ağırlıkları ve araç sınırlarının sahadaki ekiplerle ayarlanması
5. **Türkiye geneline genişleme:** aynı hat il il yeniden eğitilir (Muğla verisi ~15 dk'da üretildi)

---

### Soru-cevap için kısa yanıtlar

- **"ROC-AUC 0.73 düşük değil mi?"** Günlük tutuşma tahmini literatürde zor bir problem (çoğu çalışma 0.70-0.85 aralığında).
  Asıl ölçüt alarm bütçesi başına yakalanan yangın: rastgeleye göre 4.3 kat, eski yönteme göre 2.5 kat.
- **"Neden derin öğrenme değil?"** 5 yılda 256 yangın derin ağ için çok az. Gradient boosting az veriyle daha
  kararlı çalışır, 45 KB'tır ve açıklanabilir.
- **"Veri sızıntısı var mı?"** Bölme zamansal yapıldı; model seçimi ve kalibrasyon test yılını görmeden yapıldı.
  Etiketi üreten uydu bilgisi özelliklere girmiyor.
- **"Kendi ağırlıklarınızı mı uydurdunuz?"** Risk modelinde hayır: ağırlıkları veri belirledi. Yayılımda
  literatürdeki kurallar (ISI, McArthur) kullanıldı. Rotada ağırlıklar politika tercihi; duyarlılık analiziyle sunuluyor.
- **"Model hiç ıskaladı mı?"** Evet. Hisarönü 2021 yangınında hücre 208 içinde 124. sıradaydı: o gün bölgenin tamamı
  aşırı riskliydi (FWI 61, 48 gün yağışsız) ve 2 yıllık eğitim verisi hücreleri ayırt etmeye yetmedi. Az verinin
  dürüst bir örneği; veri yılı arttıkça (Bördübet'te 3 yıl) ayrım güçleniyor.

### Canlı demo notu

Model yalnızca yangın sezonu (Mayıs-Ekim) için doğrulandı. Sunum kış aylarındaysa canlı `/risk` bilerek kural
tabanlı skora düşer (yanıtta `yontem: kural_v2` ve `neden` görünür). Modeli canlı göstermek için geçmiş gün
geri oynatmasını kullanın:

- `GET /risk-haritasi?tarih=2021-08-03`: Muğla yangın haftası, bölge ortalaması taban riskin ~5 katı
- `GET /risk-haritasi?tarih=2024-05-10`: sakin bir bahar günü, ~0.3 katı

İki haritayı art arda göstermek "model riskli günü sakin günden ayırabiliyor mu?" sorusunu tek bakışta yanıtlar.
