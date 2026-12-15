"""AteşKes — Eğim yöntemleri karşılaştırması (Ay 2 Hafta 7).

Sultan. Backend'in kullandığı "5 nokta" yaklaşımında (merkez + K/G/D/B, 0.0009° ofset) iki formül
ile DEM rasterinden hesaplanan eğimi karşılaştırır:

  eski_5nokta   : max|merkez - komşu| / 100 m          (Hafta 1-3 sürümü)
  yeni_5nokta   : merkezi fark + cos(enlem) düzeltmesi  (Ay 4 sürümü, hesaplamalar.egim_hesapla)
  raster_30m    : DEM pikselinin np.gradient eğimi (yol ağı ve yayılım bunu kullanıyor)
  referans      : 200 m × 200 m pencerede (11×11 nokta) en küçük kareler düzlem eğimi
                  — 5 noktayla aynı ölçekte "doğru" eğim kabul edilir

Örnek noktalar pilot DEM'inden (Marmaris, 30 m) rastgele kara noktaları; deniz (yükseklik < 2 m) atlanır.

Çalıştırma:  python egim_karsilastirma.py   → veri/model/egim_karsilastirma.md
"""
from __future__ import annotations

import math
import os

import numpy as np

from dem import DEM
from hesaplamalar import egim_hesapla

KLASOR = os.path.dirname(os.path.abspath(__file__))
OFSET = 0.0009            # backend/main.py ile aynı
M_DERECE = 111_320.0


def eski_egim(y: dict, aralik=100.0) -> float:
    fark = max(abs(y["merkez"] - y[k]) for k in ("kuzey", "guney", "dogu", "bati"))
    return math.degrees(math.atan(fark / aralik))


def bes_nokta(dem: DEM, lat, lon) -> dict:
    return {"merkez": dem.yukseklik_al(lat, lon), "kuzey": dem.yukseklik_al(lat + OFSET, lon),
            "guney": dem.yukseklik_al(lat - OFSET, lon), "dogu": dem.yukseklik_al(lat, lon + OFSET),
            "bati": dem.yukseklik_al(lat, lon - OFSET)}


def duzlem_egimi(dem: DEM, lat, lon, yari_m=100.0, n=11) -> float:
    m_lat = M_DERECE
    m_lon = M_DERECE * math.cos(math.radians(lat))
    xs = np.linspace(-yari_m, yari_m, n)
    X, Y = np.meshgrid(xs, xs)
    Z = np.array([[dem.yukseklik_al(lat + y / m_lat, lon + x / m_lon) for x in xs] for y in xs])
    A = np.column_stack([X.ravel(), Y.ravel(), np.ones(X.size)])
    (a, b, _), *_ = np.linalg.lstsq(A, Z.ravel(), rcond=None)
    return math.degrees(math.atan(math.hypot(a, b)))


def karsilastir(dem: DEM, n=400, tohum=7) -> dict:
    rng = np.random.default_rng(tohum)
    min_lat, min_lon, max_lat, max_lon = dem.bbox
    pay = 0.003
    kayit = {"eski_5nokta": [], "yeni_5nokta": [], "raster_30m": [], "referans": []}
    while len(kayit["referans"]) < n:
        lat = rng.uniform(min_lat + pay, max_lat - pay)
        lon = rng.uniform(min_lon + pay, max_lon - pay)
        y = bes_nokta(dem, lat, lon)
        if min(y.values()) < 2:      # deniz / kıyı çizgisi
            continue
        kayit["eski_5nokta"].append(eski_egim(y))
        kayit["yeni_5nokta"].append(egim_hesapla(y, 100, lat=lat))
        kayit["raster_30m"].append(dem.egim_al(lat, lon))
        kayit["referans"].append(duzlem_egimi(dem, lat, lon))
    d = {k: np.array(v) for k, v in kayit.items()}
    ref = d["referans"]
    sonuc = {}
    for k in ("eski_5nokta", "yeni_5nokta", "raster_30m"):
        hata = d[k] - ref
        sonuc[k] = {"mae": float(np.mean(np.abs(hata))), "yanlilik": float(np.mean(hata)),
                    "korelasyon": float(np.corrcoef(d[k], ref)[0, 1]),
                    "p90_mutlak_hata": float(np.percentile(np.abs(hata), 90))}
    sonuc["_ozet"] = {"n": n, "ref_ortalama": float(ref.mean()), "ref_p90": float(np.percentile(ref, 90))}
    return sonuc


def rapor(s: dict) -> str:
    o = s["_ozet"]
    satir = ["# Eğim yöntemleri karşılaştırması (Hafta 7)", "",
             f"{o['n']} rastgele kara noktası, pilot DEM (Marmaris, ~30 m). Referans: 200 m × 200 m pencerede "
             f"en küçük kareler düzlem eğimi. Referans ortalama {o['ref_ortalama']:.1f}°, p90 {o['ref_p90']:.1f}°.", "",
             "| Yöntem | MAE (°) | Yanlılık (°) | Korelasyon | p90 |hata| (°) |", "|---|---|---|---|---|"]
    for k in ("eski_5nokta", "yeni_5nokta", "raster_30m"):
        m = s[k]
        satir.append(f"| {k} | {m['mae']:.2f} | {m['yanlilik']:+.2f} | {m['korelasyon']:.3f} | {m['p90_mutlak_hata']:.2f} |")
    satir += ["", "## Karar", "",
              "- **Birim:** eğim her yerde **derece** olarak saklanır (0-90). Rota motorunda araç sınırları yüzde",
              "  (%) ile ifade edildiği için yalnızca orada `yuzde = 100·tan(derece)` dönüşümü yapılır.",
              "- **Yöntem:** 5 nokta kullanılan yerde (backend /bolgeler) merkezi fark + cos(enlem) (yeni_5nokta);",
              "  DEM rasteri olan yerde (pilot, yol ağı, yayılım) raster eğimi. Eski max-fark yöntemi tek bir",
              "  komşuya bağlı olduğu için sistematik olarak YÜKSEK eğim verir (yanlılık sütunu) ve kaldırıldı.",
              "- **Normalizasyon:** risk skorunda eğim 0-35° aralığında doğrusal 0-1'e ölçeklenir",
              "  (hesaplamalar.RISK_ARALIKLARI); yayılımda ise üstel McArthur kuralı exp(0.0693·θ), 20°'de tavanlı.",
              "- Raster 30 m eğim, 200 m referanstan daha 'pürüzlü'dür (küçük ölçekli engebeyi de görür);",
              "  bu bir hata değil ölçek farkıdır — yol eğimi için 60 m pencere bu yüzden kullanılıyor.", ""]
    return "\n".join(satir)


if __name__ == "__main__":
    dem = DEM.yukle(os.path.join(KLASOR, "veri", "pilot_marmaris", "dem.npz"))
    s = karsilastir(dem)
    metin = rapor(s)
    os.makedirs(os.path.join(KLASOR, "veri", "model"), exist_ok=True)
    with open(os.path.join(KLASOR, "veri", "model", "egim_karsilastirma.md"), "w", encoding="utf-8") as f:
        f.write(metin)
    print(metin)
