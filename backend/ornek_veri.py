"""AteşKes — Dış servis kesintisinde kullanılacak örnek veri (Ay 5 · Hafta 19, Ay 6 · Hafta 24).

Sahte (uydurma) nokta ÜRETMEZ. Gerçek bir olayın arşiv verisinden üretilir:

  * Yangın noktaları: 29.07.2021 Marmaris (Hisarönü/Armutalan) yangını — NASA FIRMS VIIRS
    arşivindeki gerçek tespitler (`data-processing/veri/model/firms_mugla.csv`, Sultan).
  * Hava: aynı gün, aynı 0.1° hücre için ERA5 günlük değerleri (en yüksek sıcaklık,
    en düşük nem, en yüksek rüzgar) (`veri/model/veri_seti.csv.gz`, Sultan).
    ERA5 günlük tabloda rüzgar YÖNÜ yok → yangin_yonu_derece null.
  * Yükseklik/eğim: pilot DEM (SRTM tabanlı).

Her kayıtta kaynak = "ORNEK_VERI: ..." yazar; /bolgeler yanıtında meta.kaynak_durumu =
"ornek_veri" olur. Frontend bunu kullanıcıya açıkça göstermelidir.

    python pipeline.py --ornek-uret
"""
from __future__ import annotations

import json
from functools import lru_cache

from ayarlar import BACKEND_KLASORU, VERI_ISLEME_KLASORU

DOSYA = BACKEND_KLASORU / "ornek_veri" / "bolgeler_ornek.json"
OLAY_TARIHI = "2021-07-29"
PILOT_BBOX = (36.79, 28.17, 36.90, 28.32)
ACIKLAMA = ("ORNEK_VERI: 29.07.2021 Marmaris yangını — NASA FIRMS VIIRS arşivi + ERA5 günlük hava. "
            "Canlı veri değildir; dış servisler kullanılamadığında gösterilir.")


def uret() -> str:
    import pandas as pd

    from kaynaklar import firms as firms_kaynak
    from kaynaklar.yukseklik import _pilot_dem_ile
    from pipeline import bolge_hesapla

    model_klasoru = VERI_ISLEME_KLASORU / "veri" / "model"
    f = pd.read_csv(model_klasoru / "firms_mugla.csv", dtype={"acq_time": str})
    f = f[(f.acq_date == OLAY_TARIHI) & f.latitude.between(PILOT_BBOX[0], PILOT_BBOX[2])
          & f.longitude.between(PILOT_BBOX[1], PILOT_BBOX[3])]
    hucre = pd.read_csv(model_klasoru / "hucreler.csv")
    hava = pd.read_csv(model_klasoru / "veri_seti.csv.gz", usecols=["hucre_id", "tarih", "sicaklik_maks", "nem_min",
                                                                     "ruzgar_maks"])
    hava = hava[hava.tarih == OLAY_TARIHI].merge(hucre[["hucre_id", "lat", "lon"]], on="hucre_id")

    from hesaplamalar import haversine_mesafe
    from kaynaklar.osm import pilot_kritik_alanlar
    kritik = pilot_kritik_alanlar()

    kayitlar = []
    for r in f.itertuples():
        lat, lon = round(float(r.latitude), 5), round(float(r.longitude), 5)
        h = min(hava.itertuples(), key=lambda x: haversine_mesafe(lat, lon, x.lat, x.lon))
        nokta = {"lat": lat, "lon": lon, "tespit_zamani": firms_kaynak.tespit_zamani(r.acq_date, r.acq_time),
                 "guven": firms_kaynak.guven_normalize(r.confidence), "frp": float(r.frp), "kaynak": ACIKLAMA}
        hava_kaydi = {"sicaklik": float(h.sicaklik_maks), "nem": float(h.nem_min),
                      "ruzgar_hizi": float(h.ruzgar_maks), "ruzgar_yonu": None}
        k = bolge_hesapla(nokta, _pilot_dem_ile(lat, lon), hava_kaydi, kritik, nokta["tespit_zamani"])
        k.update({"acq_date": r.acq_date, "confidence": str(r.confidence), "kaynak_hatasi": None,
                  "son_gorulme_zamani": nokta["tespit_zamani"]})
        kayitlar.append(k)
    # Aynı koordinattaki tekrar tespitlerden yalnızca en yenisi
    tekil = {}
    for k in sorted(kayitlar, key=lambda k: k["tespit_zamani"]):
        tekil[k["bolge_id"]] = k
    veri = {"aciklama": ACIKLAMA, "olay_tarihi": OLAY_TARIHI, "kayit_sayisi": len(tekil),
            "veri": sorted(tekil.values(), key=lambda k: -(k["risk_skoru"] or 0))}
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    DOSYA.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
    yukle.cache_clear()
    return str(DOSYA)


@lru_cache(maxsize=1)
def yukle() -> list[dict]:
    if not DOSYA.exists():
        return []
    with open(DOSYA, encoding="utf-8") as f:
        return json.load(f)["veri"]
