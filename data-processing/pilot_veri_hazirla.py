"""Pilot bölge verisini indirip diske kaydeder (Ay 5, Hafta 19: "pilot bölge veri
akışlarını sabitle", "dış servis kesintisine karşı cache/fallback hazırla").

Çalıştırma (data-processing klasöründen):
    python pilot_veri_hazirla.py            # varsayılan: marmaris
    python pilot_veri_hazirla.py marmaris
    python pilot_veri_hazirla.py marmaris --yenile   # var olan dosyaları da yeniden indir

Çıktı: veri/pilot_<ad>/ altında
    dem.npz             — yükseklik rasteri (~30 m)
    yol_agi.json.gz     — yönlü yol grafı (eğim etiketli)
    noktalar.json       — kritik alanlar, itfaiye istasyonları, toplanma alanları
    arazi.npz           — ESA WorldCover arazi örtüsü (~30 m)
    meta.json           — bbox, indirme tarihi, istatistikler
Bu dosyalar repoya eklenir; demo/test internetsiz çalışır.
"""
import json
import os
import sys
import time
from datetime import datetime, timezone

from arazi_ortusu import AraziOrtusu, arazi_indir
from dem import DEM, dem_indir
from yol_agi import graf_kaydet, graf_kur, graf_yukle, osm_noktalari_cek, osm_yollari_cek

PILOT_BOLGELER = {
    # Marmaris merkez + Armutalan + İçmeler + çevre ormanlık tepeler.
    "marmaris": {"bbox": (36.79, 28.17, 36.90, 28.32), "aciklama": "Muğla / Marmaris merkez ve çevresi"},
}

KLASOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "veri")


def hazirla(ad: str, yenile: bool = False):
    bolge = PILOT_BOLGELER[ad]
    bbox = bolge["bbox"]
    hedef = os.path.join(KLASOR, f"pilot_{ad}")
    os.makedirs(hedef, exist_ok=True)

    t = time.time()
    # Overpass sık sık hata verdiği için var olan adımlar atlanır (--yenile ile zorla).
    def var(dosya):
        return not yenile and os.path.exists(os.path.join(hedef, dosya))

    print("1/4 DEM indiriliyor...")
    if var("dem.npz"):
        dem = DEM.yukle(os.path.join(hedef, "dem.npz"))
    else:
        dem = dem_indir(*bbox)
        dem.kaydet(os.path.join(hedef, "dem.npz"))
    print(f"    {dem.yukseklik.shape} piksel, {dem.piksel_m:.1f} m/piksel")

    print("2/4 OSM yol ağı indiriliyor...")
    if var("yol_agi.json.gz"):
        G = graf_yukle(os.path.join(hedef, "yol_agi.json.gz"))
    else:
        G = graf_kur(osm_yollari_cek(*bbox), dem=dem)
        graf_kaydet(G, os.path.join(hedef, "yol_agi.json.gz"))
    print(f"    {G.number_of_nodes()} düğüm, {G.number_of_edges()} yönlü kenar")

    print("3/4 Kritik alanlar / itfaiye / toplanma alanları indiriliyor...")
    if var("noktalar.json"):
        with open(os.path.join(hedef, "noktalar.json"), encoding="utf-8") as f:
            noktalar = json.load(f)
    else:
        noktalar = osm_noktalari_cek(*bbox)
        with open(os.path.join(hedef, "noktalar.json"), "w", encoding="utf-8") as f:
            json.dump(noktalar, f, ensure_ascii=False, indent=1)
    print("4/4 Arazi örtüsü (ESA WorldCover) indiriliyor...")
    if var("arazi.npz"):
        arazi = AraziOrtusu.yukle(os.path.join(hedef, "arazi.npz"))
    else:
        arazi = arazi_indir(*bbox)
        arazi.kaydet(os.path.join(hedef, "arazi.npz"))
    print(f"    {arazi.sinif.shape} piksel, oranlar: "
          f"{ {k: round(v, 3) for k, v in arazi.sinif_oranlari(*bbox).items()} }")

    sayim = {}
    for n in noktalar:
        sayim[n["tip"]] = sayim.get(n["tip"], 0) + 1
    print(f"    {sayim}")

    meta = {
        "ad": ad, "aciklama": bolge["aciklama"], "bbox": bbox,
        "indirme_zamani": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "kaynaklar": {"dem": "AWS Terrain Tiles (terrarium, SRTM tabanlı)",
                      "yollar": "OpenStreetMap / Overpass API", "noktalar": "OpenStreetMap / Overpass API",
                      "arazi": "ESA WorldCover 2021 v200 (10 m, ~30 m'ye örneklendi)"},
        "dugum": G.number_of_nodes(), "kenar": G.number_of_edges(), "nokta_sayim": sayim,
        "sure_sn": round(time.time() - t, 1),
    }
    with open(os.path.join(hedef, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print(f"Tamam ({meta['sure_sn']} sn) → {hedef}")


if __name__ == "__main__":
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    hazirla(argumanlar[0] if argumanlar else "marmaris", yenile="--yenile" in sys.argv)
