// Backend'e ulaşılamadığında gösterilen ÖRNEK veri.
// Alanlar ortak veri sözleşmesiyle (README / API_DOKUMANTASYON.md) birebir aynı.
// Değerler sabit — her açılışta aynı görünür, filtreler demoda tutarlı çalışır.
// Konum, yükseklik ve eğim gerçek araziden (SRTM 30 m, arazi.js) alındı:
// noktalar ilçe merkezlerinin 3 km yakınındaki gerçek yamaçlarda.
// guncelleme_dk_once: guncelleme_zamani bu kadar dakika önceye ayarlanır.
const mockBolgeler = [
  { bolge_id: "mugla_marmaris_01", ad: "Marmaris Kıyı Bölgesi", lat: 36.8640, lon: 28.2565, risk_skoru: 0.85, oncelik_skoru: 0.90, tahliye_skoru: 0.72, yangin_yonu_derece: 315, yayilma_hizi: "hizli", yukseklik_metre: 102, egim_derece: 18.6, guncelleme_dk_once: 4 },
  { bolge_id: "mugla_fethiye_01", ad: "Fethiye Merkez", lat: 36.6157, lon: 29.1344, risk_skoru: 0.42, oncelik_skoru: 1.00, tahliye_skoru: 0.38, yangin_yonu_derece: 200, yayilma_hizi: "orta", yukseklik_metre: 25, egim_derece: 4.3, guncelleme_dk_once: 12 },
  { bolge_id: "mugla_bodrum_01", ad: "Bodrum Yarımadası", lat: 37.0434, lon: 27.4305, risk_skoru: 0.15, oncelik_skoru: 0.80, tahliye_skoru: 0.12, yangin_yonu_derece: 0, yayilma_hizi: "yavas", yukseklik_metre: 28, egim_derece: 6.5, guncelleme_dk_once: 7 },
  { bolge_id: "mugla_koycegiz_01", ad: "Köyceğiz Gölü Çevresi", lat: 36.9333, lon: 28.7129, risk_skoru: 0.68, oncelik_skoru: 0.70, tahliye_skoru: 0.55, yangin_yonu_derece: 290, yayilma_hizi: "orta", yukseklik_metre: 62, egim_derece: 15.5, guncelleme_dk_once: 18 },
  { bolge_id: "mugla_dalaman_01", ad: "Dalaman Ova", lat: 36.7699, lon: 28.8002, risk_skoru: 0.30, oncelik_skoru: 0.50, tahliye_skoru: 0.25, yangin_yonu_derece: 225, yayilma_hizi: "yavas", yukseklik_metre: 16, egim_derece: 1.9, guncelleme_dk_once: 22 },
  { bolge_id: "mugla_milas_01", ad: "Milas Ormanları", lat: 37.3104, lon: 27.7637, risk_skoru: 0.92, oncelik_skoru: 0.95, tahliye_skoru: 0.80, yangin_yonu_derece: 20, yayilma_hizi: "hizli", yukseklik_metre: 409, egim_derece: 26.9, guncelleme_dk_once: 2 },
  { bolge_id: "mugla_ortaca_01", ad: "Ortaca", lat: 36.8364, lon: 28.7744, risk_skoru: 0.25, oncelik_skoru: 0.90, tahliye_skoru: 0.20, yangin_yonu_derece: 180, yayilma_hizi: "orta", yukseklik_metre: 28, egim_derece: 3.5, guncelleme_dk_once: 15 },
  { bolge_id: "mugla_datca_01", ad: "Datça Yarımadası", lat: 36.7300, lon: 27.6769, risk_skoru: 0.10, oncelik_skoru: 0.70, tahliye_skoru: 0.08, yangin_yonu_derece: 330, yayilma_hizi: "yavas", yukseklik_metre: 114, egim_derece: 21.4, guncelleme_dk_once: 28 }
];
