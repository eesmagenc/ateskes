# Eğim yöntemleri karşılaştırması (Hafta 7)

400 rastgele kara noktası, pilot DEM (Marmaris, ~30 m). Referans: 200 m × 200 m pencerede en küçük kareler düzlem eğimi. Referans ortalama 12.4°, p90 23.4°.

| Yöntem | MAE (°) | Yanlılık (°) | Korelasyon | p90 |hata| (°) |
|---|---|---|---|---|
| eski_5nokta | 2.44 | +0.71 | 0.910 | 5.43 |
| yeni_5nokta | 0.82 | +0.31 | 0.992 | 1.81 |
| raster_30m | 1.79 | +1.09 | 0.971 | 3.93 |

## Karar

- **Birim:** eğim her yerde **derece** olarak saklanır (0-90). Rota motorunda araç sınırları yüzde
  (%) ile ifade edildiği için yalnızca orada `yuzde = 100·tan(derece)` dönüşümü yapılır.
- **Yöntem:** 5 nokta kullanılan yerde (backend /bolgeler) merkezi fark + cos(enlem) (yeni_5nokta);
  DEM rasteri olan yerde (pilot, yol ağı, yayılım) raster eğimi. Eski max-fark yöntemi tek bir
  komşuya bağlı olduğu için sistematik olarak YÜKSEK eğim verir (yanlılık sütunu) ve kaldırıldı.
- **Normalizasyon:** risk skorunda eğim 0-35° aralığında doğrusal 0-1'e ölçeklenir
  (hesaplamalar.RISK_ARALIKLARI); yayılımda ise üstel McArthur kuralı exp(0.0693·θ), 20°'de tavanlı.
- Raster 30 m eğim, 200 m referanstan daha 'pürüzlü'dür (küçük ölçekli engebeyi de görür);
  bu bir hata değil ölçek farkıdır — yol eğimi için 60 m pencere bu yüzden kullanılıyor.
