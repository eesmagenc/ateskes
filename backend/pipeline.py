"""AteşKes — Veri toplama hattı (Ay 2 · Hafta 6/8, Ay 5 · Hafta 17).

Esma. Tek komutla:  FIRMS → yükseklik/eğim → Open-Meteo → kritik alanlar → Sultan'ın
risk/öncelik/tahliye/yayılma formülleri → SQLite.

    cd backend
    python pipeline.py                 # Türkiye bbox, son 24 saat
    python pipeline.py --limit 100     # en yeni 100 tespit
    python pipeline.py --bbox 27.2,36.5,29.5,37.6 --gun 2   # Muğla, son 48 saat
    python pipeline.py --ornek-uret    # dış servis yedeği olan örnek veri dosyasını yeniden üret

`/bolgeler` endpoint'i de veri bayatladığında (varsayılan 30 dk) aynı `calistir()`
fonksiyonunu çağırır. Aynı anda iki çalıştırma olmaz (kilit).

Yedek davranışı (Hafta 8 / 19):
  * FIRMS yoksa: çalıştırma "basarisiz" biter, DB'deki son veri dokunulmadan kalır.
  * Open-Meteo bir noktada yoksa: o noktanın önceki hava değeri korunur; hiç yoksa
    hava alanları null ve kaynak_hatasi="open_meteo" (sahte değer üretilmez).
  * Yükseklik yoksa: yukseklik/egim null, kaynak_hatasi="yukseklik", risk eğim=0 ile hesaplanır.
"""
from __future__ import annotations

import argparse
import json
import logging
import threading
import time
import uuid

from ayarlar import ayarlar
from http_istemci import KaynakHatasi
from kaynaklar import firms, meteo, osm, yukseklik
from surumler import veri_surumu
from veritabani import (bolge_ekle, bolge_getir, kaynak_kaydi_ekle, meta_oku, meta_yaz, simdi_iso,
                        veritabani_baglan)

logger = logging.getLogger("ateskes.pipeline")
_kilit = threading.Lock()
VARSAYILAN_NOKTA_LIMITI = 60


def bolge_kimligi(lat: float, lon: float) -> str:
    """Ay 1 biçimi korunuyor (frontend ve DB kayıtları bu kimliği kullanıyor)."""
    return f"nokta_{lat}_{lon}"


def bolge_hesapla(nokta: dict, yuk: dict | None, hava: dict | None, kritik: list[dict], zaman: str,
                  onceki: dict | None = None) -> dict:
    """Tek bir yangın noktası için ortak veri sözleşmesindeki kaydı üretir.
    Hesaplamalar Sultan'ın `hesaplamalar.py` fonksiyonlarıyla yapılır."""
    from hesaplamalar import (bolge_oncelik_belirle, egim_hesapla, egim_yonu_belirle, risk_skoru,
                              ruzgar_egime_uyumlu_mu, tahliye_skoru, yayilma_hizi_belirle)

    lat, lon = nokta["lat"], nokta["lon"]
    hatalar = []

    if yuk is not None:
        yukseklik_m = round(yuk["merkez"], 1)
        egim = egim_hesapla(yuk, lat=lat)
        egim_yonu = egim_yonu_belirle(yuk, lat=lat)
    elif onceki and onceki.get("egim_derece") is not None:
        yukseklik_m, egim, egim_yonu = onceki["yukseklik_metre"], onceki["egim_derece"], onceki["egim_yonu"]
    else:
        yukseklik_m = egim = egim_yonu = None
        hatalar.append("yukseklik")

    if hava is None and onceki and onceki.get("sicaklik") is not None:
        hava = {"sicaklik": onceki["sicaklik"], "nem": onceki["nem"], "ruzgar_hizi": onceki["ruzgar_hizi"],
                "ruzgar_yonu": onceki["yangin_yonu_derece"]}
        hatalar.append("open_meteo(onceki_deger)")
    elif hava is None or None in (hava.get("sicaklik"), hava.get("nem"), hava.get("ruzgar_hizi")):
        hava = None
        hatalar.append("open_meteo")

    oncelik, _, _ = bolge_oncelik_belirle(lat, lon, kritik, maks_mesafe_metre=20000)
    if hava is not None:
        risk = round(risk_skoru(hava["sicaklik"], hava["ruzgar_hizi"], hava["nem"], egim or 0.0), 3)
        tahliye = tahliye_skoru(risk, oncelik)
        uyumlu = (hava.get("ruzgar_yonu") is not None
                  and ruzgar_egime_uyumlu_mu(hava["ruzgar_yonu"], egim_yonu))
        yayilma = yayilma_hizi_belirle(hava["ruzgar_hizi"], egim or 0.0, uyumlu)
    else:
        risk = tahliye = yayilma = None

    return {
        "bolge_id": bolge_kimligi(lat, lon), "lat": lat, "lon": lon,
        "risk_skoru": risk, "oncelik_skoru": oncelik, "tahliye_skoru": tahliye,
        "yangin_yonu_derece": hava.get("ruzgar_yonu") if hava else None, "yayilma_hizi": yayilma,
        "yukseklik_metre": yukseklik_m, "egim_derece": egim, "egim_yonu": egim_yonu,
        "sicaklik": hava.get("sicaklik") if hava else None, "nem": hava.get("nem") if hava else None,
        "ruzgar_hizi": hava.get("ruzgar_hizi") if hava else None,
        "guncelleme_zamani": zaman,
        "kaynak": nokta.get("kaynak"), "tespit_zamani": nokta.get("tespit_zamani"),
        "guven": nokta.get("guven"), "frp": nokta.get("frp"),
        "son_gorulme_zamani": zaman, "veri_surumu": veri_surumu(),
        "kaynak_hatasi": ",".join(hatalar) or None,
    }


def calistir(limit: int | None = None, bbox: str | None = None, gun: int | None = None,
             bekle: bool = True) -> dict:
    """Hattı bir kez çalıştırır. bekle=False iken başka çalıştırma sürüyorsa hemen döner.
    Döner: çalıştırma raporu (durum: basarili | kismi | basarisiz | mesgul)."""
    if not _kilit.acquire(blocking=bekle):
        return {"durum": "mesgul", "mesaj": "Başka bir güncelleme sürüyor."}
    try:
        return _calistir(limit or VARSAYILAN_NOKTA_LIMITI, bbox, gun)
    finally:
        _kilit.release()


def _adim(conn, cid, kaynak, t0, baslangic, durum, sayi=0, mesaj=""):
    sure = (time.perf_counter() - t0) * 1000
    kaynak_kaydi_ekle(conn, cid, kaynak, baslangic, sure, durum, sayi, mesaj)
    return {"kaynak": kaynak, "durum": durum, "kayit": sayi, "sure_ms": round(sure, 1), "mesaj": mesaj}


def _calistir(limit: int, bbox: str | None, gun: int | None) -> dict:
    cid = uuid.uuid4().hex[:12]
    zaman = simdi_iso(ms=True)
    t_bas = time.perf_counter()
    adimlar = []
    conn = veritabani_baglan()
    try:
        # 1) FIRMS
        t0 = time.perf_counter()
        try:
            noktalar = firms.aktif_yanginlar(bbox=bbox, gun=gun)
            adimlar.append(_adim(conn, cid, "firms", t0, zaman, "basarili", len(noktalar)))
        except KaynakHatasi as e:
            adimlar.append(_adim(conn, cid, "firms", t0, zaman, "hata", 0, e.mesaj))
            rapor = {"calistirma_id": cid, "zaman": zaman, "durum": "basarisiz",
                     "mesaj": f"FIRMS alınamadı: {e.mesaj}", "adimlar": adimlar, "islenen": 0}
            meta_yaz(conn, "pipeline_son", rapor)
            return rapor
        noktalar = noktalar[:max(1, min(limit, ayarlar().bolge_limit_tavani))]
        merkezler = [(n["lat"], n["lon"]) for n in noktalar]
        oncekiler = {m: bolge_getir(conn, bolge_kimligi(*m)) for m in merkezler}

        # 2) Yükseklik (önbellekte/DB'de olanlar için ağa çıkılmaz)
        t0 = time.perf_counter()
        gereken = [m for m in merkezler if not (oncekiler[m] and oncekiler[m].get("egim_derece") is not None)]
        yukler = yukseklik.yukseklikler_toplu(gereken, conn) if gereken else {}
        bulunamayan = len(gereken) - len(yukler)
        kaynak_sayim = {}
        for y in yukler.values():
            kaynak_sayim[y["kaynak"]] = kaynak_sayim.get(y["kaynak"], 0) + 1
        adimlar.append(_adim(conn, cid, "yukseklik", t0, zaman, "basarili" if not bulunamayan else "kismi",
                             len(yukler), json.dumps({"gereken": len(gereken), "kaynaklar": kaynak_sayim,
                                                      "bulunamayan": bulunamayan}, ensure_ascii=False)))

        # 3) Hava (toplu)
        t0 = time.perf_counter()
        try:
            havalar = meteo.hava_toplu(merkezler)
            eksik = sum(1 for h in havalar if h is None)
            adimlar.append(_adim(conn, cid, "open_meteo", t0, zaman, "basarili" if not eksik else "kismi",
                                 len(havalar) - eksik))
        except KaynakHatasi as e:
            havalar = [None] * len(merkezler)
            adimlar.append(_adim(conn, cid, "open_meteo", t0, zaman, "hata", 0, e.mesaj))

        # 4) Kritik alanlar (önbellekli)
        t0 = time.perf_counter()
        kritik, kbilgi = osm.kritik_alanlar(conn)
        adimlar.append(_adim(conn, cid, "kritik_alanlar", t0, zaman, "basarili" if kritik else "hata",
                             len(kritik), f"kaynak={kbilgi.get('kaynak')} onbellek={kbilgi.get('onbellek')}"))

        # 5) Hesapla + yaz
        t0 = time.perf_counter()
        hatali = 0
        for n, m, hava in zip(noktalar, merkezler, havalar):
            y = yukler.get(m)
            kayit = bolge_hesapla(n, y, hava, kritik, zaman, oncekiler[m])
            if kayit["kaynak_hatasi"]:
                hatali += 1
            bolge_ekle(conn, kayit)
        adimlar.append(_adim(conn, cid, "hesaplama", t0, zaman, "basarili", len(noktalar),
                             f"eksik_alanli={hatali}"))

        durum = "basarili" if all(a["durum"] == "basarili" for a in adimlar) else "kismi"
        rapor = {"calistirma_id": cid, "zaman": zaman, "durum": durum, "islenen": len(noktalar),
                 "toplam_sure_ms": round((time.perf_counter() - t_bas) * 1000, 1), "adimlar": adimlar}
        meta_yaz(conn, "pipeline_son", rapor)
        meta_yaz(conn, "pipeline_son_basari", {"zaman": zaman, "calistirma_id": cid, "islenen": len(noktalar)})
        logger.info("Pipeline %s: %s, %d nokta, %.0f ms", cid, durum, len(noktalar), rapor["toplam_sure_ms"])
        return rapor
    finally:
        conn.close()


def son_rapor() -> dict | None:
    conn = veritabani_baglan()
    try:
        return meta_oku(conn, "pipeline_son")
    finally:
        conn.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description="AteşKes veri toplama hattı")
    ap.add_argument("--limit", type=int, default=VARSAYILAN_NOKTA_LIMITI, help="işlenecek en çok tespit sayısı")
    ap.add_argument("--bbox", default=None, help="batı,güney,doğu,kuzey (varsayılan FIRMS_BBOX)")
    ap.add_argument("--gun", type=int, default=None, help="kaç günlük FIRMS verisi (1-10)")
    ap.add_argument("--ornek-uret", action="store_true", help="ornek_veri/bolgeler_ornek.json dosyasını üret")
    a = ap.parse_args()
    if a.ornek_uret:
        import ornek_veri
        yol = ornek_veri.uret()
        print(f"Örnek veri yazıldı: {yol}")
        return
    rapor = calistir(a.limit, a.bbox, a.gun)
    print(json.dumps(rapor, ensure_ascii=False, indent=1))
    raise SystemExit(0 if rapor["durum"] in ("basarili", "kismi") else 1)


if __name__ == "__main__":
    main()
