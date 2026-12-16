"""Yükseklik / eğim için 5 noktalı yükseklik verisi (merkez + K/G/D/B komşular).

Ay 1 planındaki karar: ana kaynak Open-Topo-Data (SRTM 30 m, toplu sorgu), yedek Open-Elevation.
Ay 2 · Hafta 7'de iki iyileştirme:

  1. **Önbellek**: coğrafya değişmez → bir nokta bir kez sorgulanır, `yukseklik_onbellek`
     tablosunda kalır. Ay 1'de her yeni noktada 1 istek atılıyordu.
  2. **Pilot DEM**: Marmaris pilot bölgesi için Sultan'ın indirdiği SRTM tabanlı raster
     (`data-processing/veri/pilot_marmaris/dem.npz`) diskte var. Bu bbox içindeki noktalar
     hiç ağa çıkmadan, milisaniyeler içinde hesaplanır. Open-Topo-Data ile fark 0-8 m
     (bkz. data-processing/egim_karsilastirma.py).

Sıra: önbellek → pilot DEM → Open-Topo-Data (100 konum/istek = 20 nokta) → Open-Elevation.
Eğim, Sultan'ın `hesaplamalar.egim_hesapla()` fonksiyonuyla bu 5 değerden hesaplanır.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from ayarlar import PILOT_KLASORU, ayarlar
from http_istemci import KaynakHatasi, ham_kaydet, istek

logger = logging.getLogger("ateskes.kaynak.yukseklik")

OFSET_DERECE = 0.0009  # ~100 m (enlemde); Sultan'ın egim_hesapla(lat=...) boylam düzeltmesini yapar
YONLER = ["merkez", "kuzey", "guney", "dogu", "bati"]
OTD_MAKS_KONUM = 100   # Open-Topo-Data tek istekte en çok 100 konum


def bes_nokta(lat: float, lon: float) -> list[tuple[float, float]]:
    o = OFSET_DERECE
    return [(lat, lon), (lat + o, lon), (lat - o, lon), (lat, lon + o), (lat, lon - o)]


@lru_cache(maxsize=1)
def pilot_dem():
    """Pilot DEM'i bir kez yükler. Dosya yoksa None."""
    yol = PILOT_KLASORU / "dem.npz"
    if not yol.exists():
        return None
    try:
        from dem import DEM  # data-processing/dem.py (Sultan)
        return DEM.yukle(str(yol))
    except Exception as e:  # bozuk dosya → ağ kaynaklarına düş
        logger.warning("Pilot DEM yüklenemedi: %s", e)
        return None


def _bes_degeri_tamamla(degerler: list) -> dict | None:
    """Merkez yoksa kullanılamaz; eksik komşu merkezle doldurulur (eğim o yönde 0 sayılır)."""
    if degerler[0] is None:
        return None
    return {ad: float(d if d is not None else degerler[0]) for ad, d in zip(YONLER, degerler)}


def _pilot_dem_ile(lat: float, lon: float) -> dict | None:
    dem = pilot_dem()
    if dem is None:
        return None
    noktalar = bes_nokta(lat, lon)
    if not all(dem.icinde_mi(a, b) for a, b in noktalar):
        return None
    return _bes_degeri_tamamla([dem.yukseklik_al(a, b) for a, b in noktalar])


def _opentopodata(merkezler: list[tuple[float, float]]) -> dict[tuple[float, float], dict]:
    sonuc = {}
    grup_boyu = OTD_MAKS_KONUM // 5
    for bas in range(0, len(merkezler), grup_boyu):
        grup = merkezler[bas:bas + grup_boyu]
        konumlar = [p for m in grup for p in bes_nokta(*m)]
        r = istek("opentopodata", "GET", ayarlar().yukseklik_birincil,
                  params={"locations": "|".join(f"{a:.6f},{b:.6f}" for a, b in konumlar)})
        veri = r.json()
        if veri.get("status") != "OK":
            raise KaynakHatasi("opentopodata", f"durum: {veri.get('status')} {veri.get('error', '')}")
        degerler = [x.get("elevation") for x in veri["results"]]
        for i, m in enumerate(grup):
            y = _bes_degeri_tamamla(degerler[i * 5:(i + 1) * 5])
            if y is not None:
                sonuc[m] = y
        if bas == 0:
            ham_kaydet("opentopodata", veri, {"veri_tipi": "JSON (srtm30m)", "konum_sayisi": len(konumlar),
                                             "birim": "metre", "veri_seti": "SRTM 30 m"})
    return sonuc


def _open_elevation(merkezler: list[tuple[float, float]]) -> dict[tuple[float, float], dict]:
    sonuc = {}
    for bas in range(0, len(merkezler), 20):
        grup = merkezler[bas:bas + 20]
        konumlar = [p for m in grup for p in bes_nokta(*m)]
        r = istek("open_elevation", "POST", ayarlar().yukseklik_yedek,
                  json_govde={"locations": [{"latitude": a, "longitude": b} for a, b in konumlar]})
        degerler = [x.get("elevation") for x in r.json().get("results", [])]
        for i, m in enumerate(grup):
            y = _bes_degeri_tamamla(degerler[i * 5:(i + 1) * 5])
            if y is not None:
                sonuc[m] = y
    return sonuc


def yukseklikler_toplu(merkezler: list[tuple[float, float]], baglanti=None) -> dict[tuple[float, float], dict]:
    """Her merkez için {"merkez","kuzey","guney","dogu","bati","kaynak"}; bulunamayan nokta sonuçta yer almaz.

    baglanti verilirse SQLite önbelleği okunur/yazılır.
    """
    from veritabani import yukseklik_onbellege, yukseklik_onbellekten

    sonuc: dict[tuple[float, float], dict] = {}
    eksik: list[tuple[float, float]] = []
    for m in dict.fromkeys(merkezler):  # sırayı koruyarak tekilleştir
        y = yukseklik_onbellekten(baglanti, *m) if baglanti is not None else None
        if y is not None:
            sonuc[m] = y
            continue
        y = _pilot_dem_ile(*m)
        if y is not None:
            sonuc[m] = {**y, "kaynak": "pilot_dem"}
            if baglanti is not None:
                yukseklik_onbellege(baglanti, *m, y, "pilot_dem")
            continue
        eksik.append(m)

    for kaynak_adi, fonksiyon in (("opentopodata", _opentopodata), ("open_elevation", _open_elevation)):
        if not eksik:
            break
        try:
            bulunan = fonksiyon(eksik)
        except (KaynakHatasi, ValueError, KeyError) as e:
            logger.warning("Yükseklik kaynağı %s kullanılamadı: %s", kaynak_adi, e)
            continue
        for m, y in bulunan.items():
            sonuc[m] = {**y, "kaynak": kaynak_adi}
            if baglanti is not None:
                yukseklik_onbellege(baglanti, *m, y, kaynak_adi)
        eksik = [m for m in eksik if m not in bulunan]

    if eksik:
        logger.warning("%d nokta için yükseklik bulunamadı", len(eksik))
    return sonuc


def yukseklik_cek(lat: float, lon: float, baglanti=None) -> dict | None:
    """Tek nokta (Ay 1 imzası): {"merkez","kuzey","guney","dogu","bati"} ya da None."""
    y = yukseklikler_toplu([(lat, lon)], baglanti).get((lat, lon))
    if y is None:
        return None
    return {k: y[k] for k in YONLER}
