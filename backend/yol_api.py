"""AteşKes — Yol ağı, kritik alanlar ve dinamik rota izleme (Ay 4 · Hafta 13, 15, 16 — Esma).

| Plan maddesi                                                     | Endpoint                         |
|------------------------------------------------------------------|----------------------------------|
| H3/H13 Yol verisini çek, highway sınıflarını normalize et        | GET /yollar                      |
| H13 Yol segmentlerine erişilebilirlik alanlarını ekle             | GET /yol-agi (profil bazında)    |
| H13 Graph'ı endpoint ile sun                                      | GET /yol-agi?bicim=graf          |
| H15 Kritik alan verileri için cache/güncelleme stratejisi          | GET /kritik-alanlar              |
| H16 Risk güncellendiğinde rotanın yeniden hesaplanacağı akış       | POST/GET/DELETE /rota/izle       |

Dinamik rota akışı:
  1. POST /rota/izle  → rota hesaplanır, o anki `tehdit_surumu` ile birlikte kaydedilir.
  2. Yangın durumu değişir: canlı veride pipeline yeni FIRMS/hava verisi yazar
     (tehdit_surumu değişir) ya da demo için ?senaryo=... ile yeni durum verilir.
  3. GET /rota/izle/{id} → tehdit sürümü değiştiyse Sultan'ın `rotayi_yeniden_degerlendir()`
     fonksiyonu çağrılır: durum = gecerli | degisti | kesildi + Türkçe neden. Değişmediyse
     hesap yapılmaz (kayıtlı sonuç döner).
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query

from kaynaklar import osm
from semalar import HATA_YANITLARI, RotaIzlemeIstegi
from surumler import API_SURUMU, veri_surumu
from veritabani import (izlenen_rota_getir, izlenen_rota_sil, izlenen_rota_yaz, izlenen_rotalari_listele,
                        simdi_iso, veritabani_baglan)

logger = logging.getLogger("ateskes.yol")
router = APIRouter(tags=["Yol ağı & dinamik rota (Esma · Ay 4)"])


def _meta(t0: float, **ek) -> dict:
    return {"api_surumu": API_SURUMU, "veri_surumu": veri_surumu(),
            "yanit_zamani": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hesaplama_ms": round((time.perf_counter() - t0) * 1000, 1), **ek}


def _bbox_dogrula(min_lat, min_lon, max_lat, max_lon, maks_derece=1.0):
    if min_lat >= max_lat or min_lon >= max_lon:
        raise HTTPException(400, {"kod": "GECERSIZ_BBOX", "mesaj": "min değerler max değerlerden küçük olmalı."})
    if (max_lat - min_lat) > maks_derece or (max_lon - min_lon) > maks_derece:
        raise HTTPException(400, {"kod": "BBOX_COK_BUYUK",
                                  "mesaj": f"Bounding box en çok {maks_derece}° × {maks_derece}° olabilir."})


# ---------------------------------------------------------------------------
# /yollar (Ay 1 · Hafta 3 endpoint'i; Ay 4'te yedekli hale getirildi)
# ---------------------------------------------------------------------------
@router.get("/yollar", summary="Bölgedeki yolları sınıf ve eğim etiketiyle döndürür",
            responses=HATA_YANITLARI,
            response_description="ana_yol / tali_yol / servis / orman_yolu olarak sınıflandırılmış yol listesi")
def yollar_getir(
    min_lat: float = Query(..., ge=-90, le=90, description="Güney sınırı", examples=[36.80]),
    min_lon: float = Query(..., ge=-180, le=180, description="Batı sınırı", examples=[28.20]),
    max_lat: float = Query(..., ge=-90, le=90, description="Kuzey sınırı", examples=[36.88]),
    max_lon: float = Query(..., ge=-180, le=180, description="Doğu sınırı", examples=[28.30]),
    egim_ekle: bool = Query(True, description="Her yola egim_derece alanı eklensin mi"),
    kaynak: str = Query("otomatik", pattern="^(otomatik|canli|pilot)$",
                        description="otomatik: bbox pilot bölgedeyse kopya, değilse canlı Overpass · canli · pilot"),
    limit: int = Query(300, ge=1, le=5000),
):
    """Pilot bölge (Marmaris) içinde yol ağı kopyası kullanılır: anında yanıt, eğim 30 m DEM'den
    yol boyunca hesaplanmış. Dışında canlı Overpass sorgulanır; uç noktaların eğimi Sultan'ın
    `egim_hesapla()` fonksiyonuyla hesaplanır (yükseklikler önbellekli ve toplu çekilir).
    Overpass kullanılamazsa ve bbox pilotla kesişiyorsa kopyaya düşülür."""
    t0 = time.perf_counter()
    _bbox_dogrula(min_lat, min_lon, max_lat, max_lon, maks_derece=2.0)  # frontend tüm Muğla'yı istiyor (~0.75°×1.85°)
    bbox = (min_lat, min_lon, max_lat, max_lon)
    pilot = osm.pilot_bbox()
    pilotta = pilot is not None and all((pilot[0] <= a <= pilot[2]) for a in (min_lat, max_lat)) and \
        all((pilot[1] <= b <= pilot[3]) for b in (min_lon, max_lon))
    kesisir = pilot is not None and osm.bbox_kesisir(bbox, pilot)
    uyari = None

    if kaynak == "pilot" or (kaynak == "otomatik" and pilotta):
        if not kesisir:
            raise HTTPException(404, {"kod": "PILOT_BOLGE_DISI", "mesaj": "bbox pilot yol ağıyla kesişmiyor.",
                                      "detay": {"pilot_bbox": pilot}})
        yollar, veri_kaynagi = osm.yollar_pilottan(bbox, limit), "pilot_kopya"
    else:
        try:
            yollar, veri_kaynagi = osm.yollar_overpass(bbox, limit), "overpass"
        except Exception as e:
            logger.warning("Overpass yol verisi alınamadı: %s", e)
            if not kesisir:
                raise HTTPException(503, {"kod": "DIS_SERVIS_HATASI",
                                          "mesaj": "Yol verisi alınamadı (Overpass) ve bölge için yerel kopya yok."})
            yollar, veri_kaynagi = osm.yollar_pilottan(bbox, limit), "pilot_kopya"
            uyari = "Overpass kullanılamadı; pilot bölge kopyası döndürüldü."
        if egim_ekle and veri_kaynagi == "overpass":
            _uc_egimleri_ekle(yollar)

    if not egim_ekle:
        for y in yollar:
            y.pop("egim_derece", None)
    return {"toplam_yol": len(yollar), "veri": yollar,
            "meta": _meta(t0, kaynak=veri_kaynagi, uyari=uyari)}


def _uc_egimleri_ekle(yollar: list[dict]):
    """Her yolun başlangıç ve bitiş noktasında 5 noktalı eğim → ortalama (Ay 1 · Hafta 3 yöntemi)."""
    from hesaplamalar import egim_hesapla
    from kaynaklar.yukseklik import yukseklikler_toplu
    uclar = list({(round(y["koordinatlar"][i][0], 5), round(y["koordinatlar"][i][1], 5))
                  for y in yollar for i in (0, -1)})
    conn = veritabani_baglan()
    try:
        yuk = yukseklikler_toplu(uclar, conn)
    finally:
        conn.close()
    for y in yollar:
        egimler = []
        for i in (0, -1):
            m = (round(y["koordinatlar"][i][0], 5), round(y["koordinatlar"][i][1], 5))
            if m in yuk:
                egimler.append(egim_hesapla(yuk[m], lat=m[0]))
        y["egim_derece"] = round(sum(egimler) / len(egimler), 1) if egimler else None


# ---------------------------------------------------------------------------
# /yol-agi (Hafta 13)
# ---------------------------------------------------------------------------
@router.get("/yol-agi", summary="Pilot yol ağı: sınıflandırılmış yollar + araç profiline göre erişilebilirlik",
            responses=HATA_YANITLARI)
def yol_agi(
    profil: str = Query("itfaiye", pattern="^(itfaiye|tahliye)$"),
    bicim: str = Query("geojson", pattern="^(geojson|graf)$",
                       description="geojson: yol parçaları (harita için) · graf: düğüm/kenar listesi (algoritma için)"),
    min_lat: float | None = Query(None), min_lon: float | None = Query(None),
    max_lat: float | None = Query(None), max_lon: float | None = Query(None),
    yol_tipi: str | None = Query(None, pattern="^(ana_yol|tali_yol|servis|orman_yolu)$"),
    limit: int = Query(5000, ge=1, le=60000),
):
    t0 = time.perf_counter()
    from rota import ARAC_PROFILLERI
    pilot = osm.pilot_bbox()
    G = osm.pilot_graf()
    if pilot is None or G is None:
        raise HTTPException(503, {"kod": "YOL_AGI_YOK", "mesaj": "Pilot yol ağı yüklenemedi."})
    bbox = tuple(v if v is not None else d for v, d in zip((min_lat, min_lon, max_lat, max_lon), pilot))
    _bbox_dogrula(*bbox, maks_derece=2.0)
    p = ARAC_PROFILLERI[profil]

    def icinde(lat, lon):
        return bbox[0] <= lat <= bbox[2] and bbox[1] <= lon <= bbox[3]

    if bicim == "graf":
        dugumler, kenarlar = {}, []
        for u, v, d in G.edges(data=True):
            if yol_tipi and d["yol_tipi"] != yol_tipi:
                continue
            nu, nv = G.nodes[u], G.nodes[v]
            if not (icinde(nu["lat"], nu["lon"]) or icinde(nv["lat"], nv["lon"])):
                continue
            kenarlar.append([u, v, d["uzunluk_m"], d["yol_tipi"], d["egim_yuzde"],
                             abs(d["egim_yuzde"]) > p["kapat_egim_yuzde"]])
            for n, nd in ((u, nu), (v, nv)):
                dugumler[n] = [n, nd["lat"], nd["lon"], nd["z"]]
            if len(kenarlar) >= limit:
                break
        return {"profil": profil, "bbox": bbox,
                "dugum_alanlari": ["id", "lat", "lon", "yukseklik_m"],
                "kenar_alanlari": ["kaynak", "hedef", "uzunluk_m", "yol_tipi", "egim_yuzde", "profil_icin_kapali"],
                "dugumler": list(dugumler.values()), "kenarlar": kenarlar,
                "kesildi": len(kenarlar) >= limit,
                "meta": _meta(t0, toplam_dugum=G.number_of_nodes(), toplam_kenar=G.number_of_edges())}

    ozellikler, km = [], Counter()
    for parca in osm.pilot_yol_parcalari():
        if yol_tipi and parca["tip"] != yol_tipi:
            continue
        if not any(icinde(lat, lon) for lat, lon in parca["koordinatlar"]):
            continue
        tip = parca["tip"]
        km[tip] += parca["uzunluk_m"] / 1000
        ozellikler.append({
            "type": "Feature",
            "geometry": {"type": "LineString",
                         "coordinates": [[round(lon, 6), round(lat, 6)] for lat, lon in parca["koordinatlar"]]},
            "properties": {
                "katman": "yol", "osm_id": parca["osm_id"], "yol_tipi": tip, "highway": parca["highway"],
                "isim": parca["isim"], "uzunluk_m": parca["uzunluk_m"],
                "egim_ort_yuzde": parca["egim_ort_yuzde"], "egim_maks_yuzde": parca["egim_maks_yuzde"],
                "egim_derece": round(osm.egim_derece(parca["egim_ort_yuzde"]), 1),
                "hiz_kmsa": p["hiz_kmsa"][tip], "erisilebilirlik": p["erisilebilirlik"][tip],
                "sinir_ustu_egim": parca["egim_maks_yuzde"] > p["maks_egim_yuzde"],
                "profil_icin_kapali_kesim": parca["egim_maks_yuzde"] > p["kapat_egim_yuzde"],
            },
        })
        if len(ozellikler) >= limit:
            break
    return {"type": "FeatureCollection", "features": ozellikler,
            "ozet": {"profil": profil, "yol_sayisi": len(ozellikler),
                     "yol_tipi_km": {k: round(v, 1) for k, v in km.most_common()},
                     "profil_esikleri": {"maks_egim_yuzde": p["maks_egim_yuzde"],
                                         "kapat_egim_yuzde": p["kapat_egim_yuzde"]},
                     "graf": {"dugum": G.number_of_nodes(), "kenar": G.number_of_edges()}},
            "meta": _meta(t0)}


# ---------------------------------------------------------------------------
# /kritik-alanlar (Hafta 15)
# ---------------------------------------------------------------------------
@router.get("/kritik-alanlar", summary="Hastane/okul/huzurevi/köy... listesi (önbellekli; 7 günde bir yenilenir)")
def kritik_alanlar_endpoint(yenile: bool = Query(False, description="Önbelleği yok say, kaynaktan yeniden çek"),
                            tip: str | None = Query(None)):
    t0 = time.perf_counter()
    conn = veritabani_baglan()
    try:
        alanlar, bilgi = osm.kritik_alanlar(conn, yenile=yenile)
    finally:
        conn.close()
    if tip:
        alanlar = [a for a in alanlar if a.get("tip") == tip]
    return {"toplam": len(alanlar), "sayim": dict(Counter(a.get("tip") for a in alanlar)), "veri": alanlar,
            "meta": _meta(t0, guncelleme=bilgi)}


# ---------------------------------------------------------------------------
# Dinamik rota izleme (Hafta 16)
# ---------------------------------------------------------------------------
def _rota_ozet(r) -> dict:
    return r.ozet() if r is not None and r.bulundu else None


def _rota_geojson(dugumler, koordinatlar, katman, ek=None):
    return {"type": "Feature", "geometry": {"type": "LineString",
                                            "coordinates": [[round(lon, 6), round(lat, 6)] for lat, lon in koordinatlar]},
            "properties": {"katman": katman, "dugum_sayisi": len(dugumler), **(ek or {})}}


def _yanit(kayit: dict, t0: float, **ek) -> dict:
    koord = json.loads(kayit["koordinatlar_json"] or "[]")
    dugum = json.loads(kayit["dugumler_json"] or "[]")
    return {"id": kayit["id"], "durum": kayit["durum"], "neden": kayit["neden"], "profil": kayit["profil"],
            "tehdit_kaynagi": kayit["tehdit_kaynagi"], "tehdit_surumu": kayit["tehdit_surumu"],
            "olusturma": kayit["olusturma"], "guncelleme": kayit["guncelleme"],
            "ozet": json.loads(kayit["ozet_json"] or "null"),
            "rota": _rota_geojson(dugum, koord, "rota_izlenen") if koord else None,
            **ek, "meta": _meta(t0)}


@router.post("/rota/izle", status_code=201, responses=HATA_YANITLARI,
             summary="Rotayı hesapla ve izlemeye al (yangın durumu değişince yeniden değerlendirilir)")
def rota_izle(istek: RotaIzlemeIstegi):
    import rota_api  # Sultan'ın rota endpoint'leriyle aynı doğrulama ve tehdit önbelleği
    t0 = time.perf_counter()
    rota_api._bbox_kontrol((istek.bas_lat, istek.bas_lon), (istek.hedef_lat, istek.hedef_lon))
    from hesaplamalar import haversine_mesafe
    if haversine_mesafe(istek.bas_lat, istek.bas_lon, istek.hedef_lat, istek.hedef_lon) < rota_api.MIN_ROTA_MESAFESI_M:
        raise HTTPException(400, {"kod": "BASLANGIC_HEDEF_AYNI", "mesaj": "Başlangıç ve hedef çok yakın."})
    tehdit = rota_api._tehdit(istek.senaryo)
    surum = rota_api.tehdit_surumu(istek.senaryo)
    r = rota_api.pilot().motor.rota_bul(istek.bas_lat, istek.bas_lon, istek.hedef_lat, istek.hedef_lon,
                                        tehdit, istek.profil)
    zaman = simdi_iso()
    kayit = {"id": uuid.uuid4().hex[:10], "olusturma": zaman, "guncelleme": zaman, "profil": istek.profil,
             "bas_lat": istek.bas_lat, "bas_lon": istek.bas_lon, "hedef_lat": istek.hedef_lat,
             "hedef_lon": istek.hedef_lon, "tehdit_kaynagi": istek.senaryo or "canli", "tehdit_surumu": surum,
             "dugumler_json": json.dumps(r.dugumler), "koordinatlar_json": json.dumps(r.koordinatlar),
             "durum": "aktif" if r.bulundu else "rota_yok",
             "neden": "Rota hesaplandı ve izlemeye alındı." if r.bulundu else " ".join(r.aciklama),
             "ozet_json": json.dumps(_rota_ozet(r), ensure_ascii=False)}
    conn = veritabani_baglan()
    try:
        izlenen_rota_yaz(conn, kayit)
    finally:
        conn.close()
    return _yanit(kayit, t0)


def _yeniden_degerlendir(kayit: dict, senaryo: str | None) -> tuple[dict, dict]:
    """Döner: (güncel kayıt, ek bilgi). Tehdit sürümü değişmediyse hesap yapılmaz."""
    import rota_api
    from rota import RotaSonucu, rotayi_yeniden_degerlendir

    kaynak = senaryo or kayit["tehdit_kaynagi"]
    senaryo_id = None if kaynak == "canli" else kaynak
    yeni_surum = rota_api.tehdit_surumu(senaryo_id)
    if yeni_surum == kayit["tehdit_surumu"]:
        return kayit, {"yeniden_hesaplandi": False}
    yeni_tehdit = rota_api._tehdit(senaryo_id)
    dugumler = json.loads(kayit["dugumler_json"] or "[]")
    if not dugumler:  # önceki durumda rota yoktu → sıfırdan dene
        p = rota_api.pilot()
        r = p.motor.rota_bul(kayit["bas_lat"], kayit["bas_lon"], kayit["hedef_lat"], kayit["hedef_lon"],
                             yeni_tehdit, kayit["profil"])
        d = {"durum": "degisti" if r.bulundu else "kesildi",
             "neden": "Önceden rota yoktu; yeni koşullarda rota bulundu." if r.bulundu else " ".join(r.aciklama),
             "kesilen_km": None, "yeni": r}
    else:
        eski = RotaSonucu(bulundu=True, profil=kayit["profil"], dugumler=dugumler,
                          koordinatlar=[tuple(k) for k in json.loads(kayit["koordinatlar_json"])])
        d = rotayi_yeniden_degerlendir(rota_api.pilot().motor, eski, yeni_tehdit,
                                       (kayit["hedef_lat"], kayit["hedef_lon"]))
    yeni = d["yeni"]
    onceki_koord = json.loads(kayit["koordinatlar_json"] or "[]")
    guncel = dict(kayit)
    guncel.update(guncelleme=simdi_iso(), tehdit_kaynagi=kaynak, tehdit_surumu=yeni_surum,
                  durum=d["durum"], neden=d["neden"])
    if yeni is not None and yeni.bulundu:
        guncel.update(dugumler_json=json.dumps(yeni.dugumler), koordinatlar_json=json.dumps(yeni.koordinatlar),
                      ozet_json=json.dumps(_rota_ozet(yeni), ensure_ascii=False))
    elif d["durum"] == "kesildi":
        guncel.update(dugumler_json="[]", koordinatlar_json="[]", ozet_json="null")
    ek = {"yeniden_hesaplandi": True, "onceki_tehdit_surumu": kayit["tehdit_surumu"],
          "kesilen_km": d.get("kesilen_km"),
          "eski_rota_yeni_maks_tehdit": d.get("eski_rota_yeni_maks_tehdit")}
    if d["durum"] != "gecerli" and onceki_koord:
        ek["onceki_rota"] = _rota_geojson(json.loads(kayit["dugumler_json"]), onceki_koord, "rota_onceki")
    return guncel, ek


@router.get("/rota/izle/{rota_id}", responses=HATA_YANITLARI,
            summary="İzlenen rotanın güncel durumu (tehdit değiştiyse yeniden değerlendirilir)")
def rota_izle_durum(rota_id: str, senaryo: str | None = Query(
        None, description="Yeni tehdit durumu (demo). Boşsa kaydın kendi kaynağı (canlıysa DB'nin son hali).")):
    t0 = time.perf_counter()
    conn = veritabani_baglan()
    try:
        kayit = izlenen_rota_getir(conn, rota_id)
        if kayit is None:
            raise HTTPException(404, {"kod": "ROTA_YOK", "mesaj": f"İzlenen rota yok: {rota_id}"})
        guncel, ek = _yeniden_degerlendir(kayit, senaryo)
        if ek["yeniden_hesaplandi"]:
            izlenen_rota_yaz(conn, guncel)
    finally:
        conn.close()
    return _yanit(guncel, t0, **ek)


@router.get("/rota/izle", summary="İzlenen rotalar (degerlendir=true ise hepsi güncel tehditle kontrol edilir)")
def rota_izle_liste(degerlendir: bool = Query(False), limit: int = Query(50, ge=1, le=500)):
    t0 = time.perf_counter()
    conn = veritabani_baglan()
    try:
        kayitlar = izlenen_rotalari_listele(conn, limit)
        sonuc = []
        for k in kayitlar:
            ek = {}
            if degerlendir:
                try:
                    k, ek = _yeniden_degerlendir(k, None)
                    if ek["yeniden_hesaplandi"]:
                        izlenen_rota_yaz(conn, k)
                except HTTPException as e:  # ör. canlı veride aktif yangın kalmadı
                    ek = {"degerlendirme_hatasi": e.detail}
            sonuc.append({"id": k["id"], "durum": k["durum"], "neden": k["neden"], "profil": k["profil"],
                          "tehdit_kaynagi": k["tehdit_kaynagi"], "tehdit_surumu": k["tehdit_surumu"],
                          "guncelleme": k["guncelleme"], **{a: b for a, b in ek.items() if a != "onceki_rota"}})
    finally:
        conn.close()
    return {"toplam": len(sonuc), "veri": sonuc, "meta": _meta(t0)}


@router.delete("/rota/izle/{rota_id}", status_code=204, summary="Rotayı izlemeden çıkar")
def rota_izle_sil(rota_id: str):
    conn = veritabani_baglan()
    try:
        if not izlenen_rota_sil(conn, rota_id):
            raise HTTPException(404, {"kod": "ROTA_YOK", "mesaj": f"İzlenen rota yok: {rota_id}"})
    finally:
        conn.close()
    return None


