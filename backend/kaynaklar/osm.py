"""OpenStreetMap — yollar ve kritik alanlar (Ay 1 · Hafta 3, Ay 4 · Hafta 13 ve 15).

Overpass genel sunucusu sık sık 429/504 dönüyor; Sultan'ın raporunda geliştirme
bilgisayarının IP'sinin kalıcı engellendiği de not edildi. Bu yüzden her iki veri için de
yedek var:

* **Yollar**: canlı Overpass → olmazsa (veya istenirse) pilot bölge yol ağı kopyası
  (`data-processing/veri/pilot_marmaris/yol_agi.json.gz`, 21.888 düğüm). Kopyadaki
  her kenarın eğimi 30 m DEM'den hesaplanmış durumda.
* **Kritik alanlar**: SQLite önbelleği (varsayılan 7 gün geçerli) → canlı Overpass
  → pilot bölge kopyası (`noktalar.json`).

Yol sınıfları (Hafta 13 normalizasyonu): Sultan'ın `yol_agi.HIGHWAY_TIPI` eşlemesi
kullanılıyor — `ana_yol | tali_yol | servis | orman_yolu`. Ay 1'deki eşleme `path`
(yaya patikası) değerini orman yolu sayıyordu; araç rotasına girmemesi gerektiği için
artık dışarıda.
"""
from __future__ import annotations

import json
import logging
import math
import threading
from collections import defaultdict
from functools import lru_cache

from ayarlar import PILOT_KLASORU, ayarlar
from http_istemci import KaynakHatasi, ham_kaydet, istek

logger = logging.getLogger("ateskes.kaynak.osm")
KAYNAK = "overpass"


def highway_tipi() -> dict:
    from yol_agi import HIGHWAY_TIPI  # data-processing/yol_agi.py (Sultan) — tek doğruluk kaynağı
    return HIGHWAY_TIPI


def egim_derece(yuzde: float) -> float:
    return math.degrees(math.atan(abs(yuzde) / 100.0))


# ---------------------------------------------------------------------------
# Yollar — canlı Overpass
# ---------------------------------------------------------------------------
BUYUK_ALAN_DERECE2 = 0.05  # ~25 km × 20 km üstü "geniş alan"
_YOL_ONBELLEGI: dict = {}
_YOL_KILIDI = threading.Lock()  # (bbox, limit) → (zaman, sonuç); yollar günler içinde değişmez
YOL_ONBELLEK_SN = 24 * 3600


def yollar_overpass(bbox: tuple[float, float, float, float], limit: int = 300) -> list[dict]:
    """bbox: (min_lat, min_lon, max_lat, max_lon). Döner: [{osm_id, tip, highway, isim, koordinatlar}]
    Aynı bbox 24 saat içinde tekrar istenirse Overpass'a gidilmez (genel sunucuda sorgu 20-40 sn sürebiliyor)."""
    import time
    anahtar = (tuple(round(x, 4) for x in bbox), limit)
    kayit = _YOL_ONBELLEGI.get(anahtar)
    if kayit and time.time() - kayit[0] < YOL_ONBELLEK_SN:
        return [dict(y) for y in kayit[1]]
    with _YOL_KILIDI:  # aynı anda gelen istekler (ör. açılış ısıtması + ilk kullanıcı) tek sorgu paylaşır
        kayit = _YOL_ONBELLEGI.get(anahtar)
        if kayit and time.time() - kayit[0] < YOL_ONBELLEK_SN:
            return [dict(y) for y in kayit[1]]
        sonuc = _yollar_overpass_cek(bbox, limit)
        if len(_YOL_ONBELLEGI) > 200:
            _YOL_ONBELLEGI.clear()
        _YOL_ONBELLEGI[anahtar] = (time.time(), sonuc)
    return [dict(y) for y in sonuc]


def _yollar_overpass_cek(bbox, limit):
    min_lat, min_lon, max_lat, max_lon = bbox
    tipler = highway_tipi()
    sorgulanan = list(tipler)
    if (max_lat - min_lat) * (max_lon - min_lon) > BUYUK_ALAN_DERECE2:
        # İl ölçeğinde tüm sokaklar on binlerce yol demek (Overpass zaman aşımı + MB'larca yanıt).
        # Geniş alanda yalnızca ana ve tali yollar; ayrıntı için daha küçük bbox istenir.
        sorgulanan = [h for h in tipler if tipler[h] == "ana_yol" or h.startswith(("secondary", "tertiary"))]
    sorgu = (f'[out:json][timeout:90];way["highway"~"^({"|".join(sorgulanan)})$"]'
             f"({min_lat},{min_lon},{max_lat},{max_lon});out geom;")
    r = istek(KAYNAK, "POST", ayarlar().overpass_url, data={"data": sorgu}, zaman_asimi=90, deneme=2)
    try:
        elemanlar = r.json()["elements"]
    except (ValueError, KeyError) as e:
        raise KaynakHatasi(KAYNAK, f"yanıt çözülemedi: {e}") from e
    ham_kaydet(KAYNAK, elemanlar[:50], {"veri_tipi": "JSON (Overpass ways, out geom)", "bbox": bbox,
                                         "eleman_sayisi": len(elemanlar)})
    sonuc = []
    for e in elemanlar:
        etiket = e.get("tags", {})
        tip = tipler.get(etiket.get("highway", ""))
        geometri = e.get("geometry", [])
        if tip is None or len(geometri) < 2:
            continue
        sonuc.append({"osm_id": e.get("id"), "tip": tip, "highway": etiket.get("highway"),
                      "isim": etiket.get("name", "isimsiz"),
                      "koordinatlar": [(round(n["lat"], 6), round(n["lon"], 6)) for n in geometri]})
    sira = {"ana_yol": 0, "tali_yol": 1, "servis": 2, "orman_yolu": 3}
    sonuc.sort(key=lambda y: (sira.get(y["tip"], 9), -len(y["koordinatlar"])))  # limit önce ana yolları kessin
    return sonuc[:limit]


# ---------------------------------------------------------------------------
# Yollar — pilot yol ağı kopyası (graf → yol parçaları)
# ---------------------------------------------------------------------------
def pilot_bbox() -> tuple[float, float, float, float] | None:
    yol = PILOT_KLASORU / "meta.json"
    if not yol.exists():
        return None
    with open(yol, encoding="utf-8") as f:
        return tuple(json.load(f)["bbox"])


def bbox_kesisir(a, b) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


@lru_cache(maxsize=1)
def pilot_graf():
    """Pilot yol ağını yükler (senaryolar.pilot() zaten yüklediyse onu kullanır)."""
    try:
        from senaryolar import pilot
        return pilot().G
    except Exception as e:
        logger.warning("Pilot yol ağı yüklenemedi: %s", e)
        return None


@lru_cache(maxsize=1)
def pilot_yol_parcalari() -> list[dict]:
    """Graf kenarlarını OSM yolu (way) bazında polyline'lara birleştirir.
    Her parça: osm_id, tip, highway, isim, koordinatlar, uzunluk_m, egim_ort_yuzde, egim_maks_yuzde."""
    G = pilot_graf()
    if G is None:
        return []
    yollar: dict = defaultdict(dict)  # way_id → {frozenset(u,v): veri}
    for u, v, d in G.edges(data=True):
        yollar[d["osm_way_id"]].setdefault(frozenset((u, v)), (u, v, d))
    parcalar = []
    for way_id, kenarlar in yollar.items():
        komsu = defaultdict(list)
        for u, v, d in kenarlar.values():
            komsu[u].append((v, d))
            komsu[v].append((u, d))
        ziyaret = set()
        # Uç düğümlerden (derece 1) başla; halka yollar için kalanlardan
        baslangiclar = [n for n in komsu if len(komsu[n]) == 1] + list(komsu)
        for bas in baslangiclar:
            if all(frozenset((bas, k)) in ziyaret for k, _ in komsu[bas]):
                continue
            zincir, simdiki = [bas], bas
            uzunluk = egim_top = egim_maks = 0.0
            ilk = None
            while True:
                sonraki = next(((k, d) for k, d in komsu[simdiki]
                                if frozenset((simdiki, k)) not in ziyaret), None)
                if sonraki is None:
                    break
                k, d = sonraki
                ziyaret.add(frozenset((simdiki, k)))
                zincir.append(k)
                L = d["uzunluk_m"]
                uzunluk += L
                egim_top += abs(d["egim_yuzde"]) * L
                egim_maks = max(egim_maks, abs(d["egim_yuzde"]))
                ilk = ilk or d
                simdiki = k
            if len(zincir) < 2 or ilk is None:
                continue
            parcalar.append({
                "osm_id": way_id, "tip": ilk["yol_tipi"], "highway": ilk["highway"],
                "isim": ilk["isim"] or "isimsiz",
                "koordinatlar": [(G.nodes[n]["lat"], G.nodes[n]["lon"]) for n in zincir],
                "uzunluk_m": round(uzunluk, 1),
                "egim_ort_yuzde": round(egim_top / uzunluk, 1) if uzunluk else 0.0,
                "egim_maks_yuzde": round(egim_maks, 1),
            })
    return parcalar


def yollar_pilottan(bbox, limit: int = 300) -> list[dict]:
    """Pilot kopyadan bbox ile kesişen yol parçaları (ana yollar önce)."""
    sira = {"ana_yol": 0, "tali_yol": 1, "servis": 2, "orman_yolu": 3}
    secilen = []
    for p in pilot_yol_parcalari():
        if any(bbox[0] <= lat <= bbox[2] and bbox[1] <= lon <= bbox[3] for lat, lon in p["koordinatlar"]):
            secilen.append(p)
    secilen.sort(key=lambda p: (sira.get(p["tip"], 9), -p["uzunluk_m"]))
    return [{**p, "egim_derece": round(egim_derece(p["egim_ort_yuzde"]), 1)} for p in secilen[:limit]]


# ---------------------------------------------------------------------------
# Kritik alanlar (hastane, okul, huzurevi, köy, ...)
# ---------------------------------------------------------------------------
def pilot_kritik_alanlar() -> list[dict]:
    yol = PILOT_KLASORU / "noktalar.json"
    if not yol.exists():
        return []
    with open(yol, encoding="utf-8") as f:
        return [n for n in json.load(f) if n.get("tip") not in ("itfaiye", "toplanma_alani")]


_yenileme_kilidi = threading.Lock()


def _birlestir(canli: list[dict], pilot: list[dict]) -> list[dict]:
    """Muğla geneli canlı OSM listesi (hastane/okul/huzurevi/köy) + pilot kopyadaki ek tipler
    (otel, kamp, sağlık ocağı). ~50 m içindeki aynı tip tekrarlar atılır."""
    from hesaplamalar import haversine_mesafe
    sonuc = list(canli)
    for p in pilot:
        if not any(c["tip"] == p["tip"] and haversine_mesafe(c["lat"], c["lon"], p["lat"], p["lon"]) < 50
                   for c in canli):
            sonuc.append(p)
    return sonuc


def kritik_alanlari_overpasstan_yenile() -> int:
    """Overpass'tan çekip DB'ye yazar (Muğla geneli ~35 sn sürebilir). Döner: alan sayısı, olmazsa 0."""
    from hesaplamalar import osm_kritik_alanlari_cek  # Sultan — Overpass sorgusu
    from veritabani import kritik_alanlari_yaz, veritabani_baglan
    if not _yenileme_kilidi.acquire(blocking=False):
        return 0  # zaten bir yenileme sürüyor
    try:
        alanlar = osm_kritik_alanlari_cek(limit=200, deneme_sayisi=2)
        if not alanlar:
            return 0
        conn = veritabani_baglan()
        try:
            kritik_alanlari_yaz(conn, _birlestir(alanlar, pilot_kritik_alanlar()), "overpass")
        finally:
            conn.close()
        logger.info("Kritik alanlar Overpass'tan yenilendi: %d alan", len(alanlar))
        return len(alanlar)
    except Exception as e:
        logger.warning("Kritik alanlar Overpass'tan alınamadı: %s", type(e).__name__)
        return 0
    finally:
        _yenileme_kilidi.release()


def kritik_alanlar(baglanti, yenile: bool = False) -> tuple[list[dict], dict]:
    """Önbellek → (Overpass) → pilot kopya. Döner: (alanlar, {"kaynak", "zaman", "sayi", "onbellek", ...}).

    Overpass Muğla geneli sorguda ~35 sn sürüyor. Kullanıcı isteği bunu beklemesin diye:
      * önbellek tazeyse doğrudan döner,
      * bayatsa / hiç yoksa elindeki en iyi listeyi (bayat önbellek ya da pilot kopya) HEMEN döner
        ve yenilemeyi arka planda başlatır,
      * yenile=True ise Overpass'ı bekler (GET /v1/kritik-alanlar?yenile=true).
    """
    from datetime import datetime, timedelta, timezone

    from veritabani import iso_oku, kritik_alanlari_oku, kritik_alanlari_yaz, meta_oku

    if yenile:
        kritik_alanlari_overpasstan_yenile()
    bilgi = meta_oku(baglanti, "kritik_alan_guncelleme")
    alanlar = kritik_alanlari_oku(baglanti)
    taze = False
    if bilgi and alanlar:
        zaman = iso_oku(bilgi.get("zaman"))
        tazelik = timedelta(hours=ayarlar().kritik_alan_tazelik_saat)
        # Pilot kopyadan gelmiş veri en çok 1 saat "taze" sayılır: Overpass açılınca güncellensin
        sinir = tazelik if bilgi.get("kaynak") == "overpass" else timedelta(hours=1)
        taze = zaman is not None and datetime.now(timezone.utc) - zaman < sinir
    if taze:
        return alanlar, {**bilgi, "onbellek": True}

    if not alanlar:
        alanlar = pilot_kritik_alanlar()
        if alanlar:
            kritik_alanlari_yaz(baglanti, alanlar, "pilot_kopya")
        bilgi = meta_oku(baglanti, "kritik_alan_guncelleme") or {}
    if not yenile:
        threading.Thread(target=kritik_alanlari_overpasstan_yenile, name="kritik-alan-yenile", daemon=True).start()
    return alanlar, {**(bilgi or {}), "onbellek": True, "arka_planda_yenileniyor": not yenile}
