"""AteşKes — Rota / tahliye / senaryo endpoint'leri (Ay 4-5).

Sultan'ın data-processing/ modüllerini (rota.py, tahliye.py, yayilim.py,
senaryolar.py) FastAPI'ye bağlar (Sultan, Ay 4-5). main.py'de router olarak eklenir.

Esma'nın eklemeleri (Ay 4 · Hafta 14-16):
  * Geçersiz başlangıç/hedef yönetimi: koordinat aralığı, pilot bbox, başlangıç = hedef,
    yola çok uzak nokta → anlamlı 400/422 (Hafta 14).
  * Her yanıtta `meta`: api/veri sürümü, `tehdit_surumu`, hesaplama süresi (Hafta 14-15).
    Rota ve tahliye aynı `tehdit_surumu`nu döndürüyorsa aynı yangın durumuyla hesaplanmıştır.
  * Canlı veride tehdit alanı, DB'deki yangın kayıtlarının durumuna göre önbelleklenir:
    pipeline yeni veri yazana kadar tüm rota/tahliye istekleri AYNI tehdit anlık görüntüsünü
    kullanır (Hafta 15).
  * Dinamik senaryo (`dinamik_ruzgar_donusu`) artık /rota, /tahliye, /mudahale'de de
    kullanılabilir: rüzgar döndükten SONRAKİ durumu temsil eder (Hafta 16).

Yangın kaynağı iki türlü verilebilir:
  * ?senaryo=yuksek_risk  → senaryolar.py'deki tekrarlanabilir pilot senaryo (demo için)
  * parametre yoksa       → veritabanındaki gerçek FIRMS noktalarından pilot bölgedekiler
Şu an yalnızca pilot bölge (Marmaris) yol ağı yüklü; bbox dışı istek 400 döner.
"""
import json
import logging
import os
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query

import ayarlar as _ayarlar  # noqa: F401  (data-processing yolunu ekler)
from hesaplamalar import YON_ACISI, haversine_mesafe  # noqa: E402
from rota import ARAC_PROFILLERI, rotalari_karsilastir  # noqa: E402
from senaryolar import CIKTI, SENARYOLAR, _yanginlari_kur, pilot, senaryo_calistir  # noqa: E402
from surumler import API_SURUMU, veri_surumu  # noqa: E402
from tahliye import mudahale_plani, tahliye_listesi  # noqa: E402
from yayilim import TehditAlani, YanginNoktasi  # noqa: E402

logger = logging.getLogger("ateskes.rota")
router = APIRouter(tags=["Rota & Tahliye (Sultan)"])

MIN_ROTA_MESAFESI_M = 30       # başlangıç ve hedef bundan yakınsa rota anlamsız
MAKS_YOLA_UZAKLIK_M = 2000     # nokta en yakın yoldan bu kadar uzaksa uyarı


def _hata(durum: int, kod: str, mesaj: str, detay=None):
    raise HTTPException(durum, {"kod": kod, "mesaj": mesaj, "detay": detay})


def _bbox_kontrol(*noktalar):
    p = pilot()
    min_lat, min_lon, max_lat, max_lon = p.meta["bbox"]
    for lat, lon in noktalar:
        if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
            _hata(400, "PILOT_BOLGE_DISI", f"Nokta ({lat}, {lon}) pilot bölge dışında.",
                  {"pilot_bbox": p.meta["bbox"], "pilot": p.meta.get("ad")})


def _meta(t0: float, senaryo: str | None, **ek) -> dict:
    return {"api_surumu": API_SURUMU, "veri_surumu": veri_surumu(), "tehdit_surumu": tehdit_surumu(senaryo),
            "yanit_zamani": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hesaplama_ms": round((time.perf_counter() - t0) * 1000, 1), **ek}


# ---------------------------------------------------------------------------
# Yangın kaynakları
# ---------------------------------------------------------------------------
def _db_yanginlari() -> list[YanginNoktasi]:
    """Veritabanındaki (FIRMS + Open-Meteo ile işlenmiş) noktalardan pilot bölgedekiler."""
    from veritabani import tum_bolgeleri_getir, veritabani_baglan
    p = pilot()
    min_lat, min_lon, max_lat, max_lon = p.meta["bbox"]
    conn = veritabani_baglan()
    satirlar = tum_bolgeleri_getir(conn)
    conn.close()
    sonuc = []
    for b in satirlar:
        if not (min_lat <= b["lat"] <= max_lat and min_lon <= b["lon"] <= max_lon):
            continue
        if b.get("ruzgar_hizi") is None or b.get("yangin_yonu_derece") is None:
            continue
        yon = b.get("egim_yonu")
        sonuc.append(YanginNoktasi(
            lat=b["lat"], lon=b["lon"], ruzgar_hizi=b["ruzgar_hizi"], ruzgar_yonu=b["yangin_yonu_derece"],
            sicaklik=b.get("sicaklik") or 30, nem=b.get("nem") or 30, egim_derece=b.get("egim_derece") or 0,
            yukari_yon=YON_ACISI.get(yon) if isinstance(yon, str) else None, ad=b["bolge_id"],
            yakit=round(p.arazi.yakit_orani(b["lat"], b["lon"], 150), 2) if p.arazi is not None else 1.0))
    return sonuc


def _dinamik_yanginlari(tanim) -> list[YanginNoktasi]:
    """Dinamik senaryonun 'sonra' durumu (senaryolar._dinamik_calistir ile aynı kurgu)."""
    p = pilot()
    temel = _yanginlari_kur(p, SENARYOLAR[tanim["temel"]])
    s = tanim["sonra"]
    sonra = [replace(y, ruzgar_hizi=s["ruzgar_hizi"], ruzgar_yonu=s["ruzgar_yonu"]) for y in temel]
    sonra.append(p.yangin(**dict(s["ek_yangin"]), ruzgar_hizi=s["ruzgar_hizi"], ruzgar_yonu=s["ruzgar_yonu"],
                          sicaklik=temel[0].sicaklik, nem=temel[0].nem))
    return sonra


def _yanginlar(senaryo: str | None) -> list[YanginNoktasi]:
    if senaryo:
        if senaryo not in SENARYOLAR:
            _hata(404, "SENARYO_YOK", f"Senaryo yok: {senaryo}", {"secenekler": list(SENARYOLAR)})
        tanim = SENARYOLAR[senaryo]
        return _dinamik_yanginlari(tanim) if "temel" in tanim else _yanginlari_kur(pilot(), tanim)
    y = _db_yanginlari()
    if not y:
        _hata(404, "AKTIF_YANGIN_YOK", "Pilot bölgede aktif yangın kaydı yok. Demo için ?senaryo=yuksek_risk kullanın.",
              {"secenekler": list(SENARYOLAR)})
    return y


# ---------------------------------------------------------------------------
# Tehdit alanı ve sürümü (Hafta 15)
# ---------------------------------------------------------------------------
def _canli_durum_anahtari() -> str:
    """DB'deki pilot bölge kayıtlarının durumunu özetler; pipeline yeni veri yazınca değişir."""
    from veritabani import veritabani_baglan
    min_lat, min_lon, max_lat, max_lon = pilot().meta["bbox"]
    conn = veritabani_baglan()
    try:
        sayi, son = conn.execute(
            "SELECT COUNT(*), MAX(guncelleme_zamani) FROM bolgeler WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
            (min_lat, max_lat, min_lon, max_lon)).fetchone()
    finally:
        conn.close()
    return f"canli:{son or 'yok'}:{sayi}"


def tehdit_surumu(senaryo: str | None) -> str:
    return f"senaryo:{senaryo}" if senaryo else _canli_durum_anahtari()


@lru_cache(maxsize=16)
def _tehdit_onbellek(senaryo: str | None):
    return TehditAlani(_yanginlar(senaryo), arazi=pilot().arazi)


_canli_kilit = threading.Lock()
_canli_tehdit: dict = {}


def _tehdit(senaryo):
    """Senaryolar sabit → kalıcı önbellek. Canlı veri → DB durumu değişene kadar aynı anlık görüntü."""
    if senaryo:
        return _tehdit_onbellek(senaryo)
    anahtar = _canli_durum_anahtari()
    with _canli_kilit:
        if _canli_tehdit.get("anahtar") != anahtar:
            _canli_tehdit.update(anahtar=anahtar, tehdit=TehditAlani(_yanginlar(None), arazi=pilot().arazi))
        return _canli_tehdit["tehdit"]


# ---------------------------------------------------------------------------
@router.get("/pilot", summary="Pilot bölge bilgisi (bbox, graf boyutu, itfaiye ve toplanma alanları)")
def pilot_bilgi():
    p = pilot()
    return {**p.meta, "itfaiyeler": p.itfaiyeler, "toplanma_alanlari": p.toplanma,
            "arac_profilleri": list(ARAC_PROFILLERI)}


@router.get("/senaryolar", summary="Tekrarlanabilir demo senaryoları")
def senaryo_listesi():
    return [{"id": k, "baslik": v["baslik"], "beklenen": v["beklenen"]} for k, v in SENARYOLAR.items()]


@router.get("/senaryolar/{senaryo_id}", summary="Senaryonun tüm sonucu (GeoJSON: yangın, tahmini çevre, rotalar, kritik alanlar)")
def senaryo_geojson(senaryo_id: str, yeniden_hesapla: bool = False):
    if senaryo_id not in SENARYOLAR:
        _hata(404, "SENARYO_YOK", f"Senaryo yok: {senaryo_id}", {"secenekler": list(SENARYOLAR)})
    yol = os.path.join(CIKTI, f"{senaryo_id}.geojson")
    if yeniden_hesapla or not os.path.exists(yol):
        senaryo_calistir(senaryo_id, kaydet=True)
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


@router.get("/rota", summary="Yangına ve eğime duyarlı rota + en kısa rotayla karşılaştırma")
def rota(
    bas_lat: float = Query(..., ge=-90, le=90, examples=[36.8616]),
    bas_lon: float = Query(..., ge=-180, le=180, examples=[28.2451]),
    hedef_lat: float = Query(..., ge=-90, le=90, examples=[36.8704]),
    hedef_lon: float = Query(..., ge=-180, le=180, examples=[28.2679]),
    profil: str = Query("itfaiye", description="itfaiye | tahliye"),
    senaryo: str | None = Query(None, description="Boşsa veritabanındaki gerçek yangınlar kullanılır"),
):
    t0 = time.perf_counter()
    if profil not in ARAC_PROFILLERI:
        _hata(400, "GECERSIZ_PROFIL", f"Bilinmeyen araç profili: {profil}", {"secenekler": list(ARAC_PROFILLERI)})
    _bbox_kontrol((bas_lat, bas_lon), (hedef_lat, hedef_lon))
    mesafe = haversine_mesafe(bas_lat, bas_lon, hedef_lat, hedef_lon)
    if mesafe < MIN_ROTA_MESAFESI_M:
        _hata(400, "BASLANGIC_HEDEF_AYNI", f"Başlangıç ve hedef arası {mesafe:.0f} m; rota için en az "
                                            f"{MIN_ROTA_MESAFESI_M} m olmalı.")
    p = pilot()
    uyarilar = []
    for ad, (lat, lon) in (("baslangic", (bas_lat, bas_lon)), ("hedef", (hedef_lat, hedef_lon))):
        _, uzaklik = p.motor.bulucu.en_yakin(lat, lon)
        if uzaklik is not None and uzaklik > MAKS_YOLA_UZAKLIK_M:
            uyarilar.append(f"{ad} noktası en yakın yola {uzaklik:.0f} m uzaklıkta (deniz/arazi içi olabilir).")
    k = rotalari_karsilastir(p.motor, (bas_lat, bas_lon), (hedef_lat, hedef_lon), _tehdit(senaryo), profil)
    if not k["onerilen"].bulundu:
        return {"bulundu": False, "aciklama": k["onerilen"].aciklama or k["aciklama"],
                "meta": _meta(t0, senaryo, uyarilar=uyarilar)}
    return {
        "bulundu": True,
        "aciklama": k["aciklama"],
        "onerilen": k["onerilen"].geojson({"katman": "rota_onerilen"}),
        "en_kisa": k["en_kisa"].geojson({"katman": "rota_en_kisa"}) if k["en_kisa"].bulundu else None,
        "meta": _meta(t0, senaryo, uyarilar=uyarilar, rota_hesap_ms=round(k["onerilen"].hesap_ms, 1)),
    }


@router.get("/tahliye", summary="Kritik alanların tahliye öncelik listesi (güvenlik payıyla)")
def tahliye(senaryo: str | None = Query(None), limit: int = Query(30, ge=1, le=500)):
    t0 = time.perf_counter()
    p = pilot()
    kayitlar, _ = tahliye_listesi(p.motor, p.noktalar, _tehdit(senaryo), p.toplanma)
    sayim = {d: sum(1 for k in kayitlar if k.durum == d) for d in ("ACIL", "HAZIRLIK", "IZLE")}
    return {"sayim": sayim, "toplam": len(kayitlar), "veri": [k.sozluk() for k in kayitlar[:limit]],
            "meta": _meta(t0, senaryo)}


@router.get("/mudahale", summary="En uygun itfaiye istasyonundan yangının arka tarafına rota")
def mudahale(senaryo: str | None = Query(None)):
    t0 = time.perf_counter()
    p = pilot()
    yanginlar = _yanginlar(senaryo)
    tehdit = _tehdit(senaryo)
    # En riskli yangına müdahale
    hedef = max(yanginlar, key=lambda y: y.risk)
    m = mudahale_plani(p.motor, hedef, tehdit, p.itfaiyeler)
    if not m.get("bulundu"):
        return m | {"meta": _meta(t0, senaryo)}
    return ({k: v for k, v in m.items() if k != "rota"} | {"rota": m["rota"].geojson({"katman": "rota_mudahale"})}
            | {"meta": _meta(t0, senaryo)})


@router.get("/tehdit-izgarasi", summary="Isı haritası için tehdit ızgarası [[lat, lon, tehdit], ...]")
def tehdit_izgarasi(senaryo: str | None = Query(None), adim: int = Query(50, ge=10, le=120)):
    t0 = time.perf_counter()
    p = pilot()
    tehdit = _tehdit(senaryo)
    return {"bbox": p.meta["bbox"], "noktalar": tehdit.izgara(*p.meta["bbox"], adim=adim),
            "tahmini_cevre_1sa": tehdit.tahmini_cevre(1), "tahmini_cevre_3sa": tehdit.tahmini_cevre(3),
            "meta": _meta(t0, senaryo)}


# ---------------------------------------------------------------------------
# Risk modeli (Ay 3 · Hafta 12)
# ---------------------------------------------------------------------------
@router.get("/risk", summary="Bir noktanın yangın çıkma riski (model_v1; kapsam dışıysa kural tabanlı yedek)")
def risk(lat: float = Query(..., ge=-90, le=90, examples=[37.03]),
         lon: float = Query(..., ge=-180, le=180, examples=[28.35]),
         gun: int = Query(0, ge=0, le=1, description="0 bugün, 1 yarın"),
         sicaklik: float | None = Query(None, ge=-30, le=55), nem: float | None = Query(None, ge=0, le=100),
         ruzgar: float | None = Query(None, ge=0, le=150), egim: float | None = Query(None, ge=0, le=90)):
    from risk_modeli import risk_tahmini
    return risk_tahmini(lat, lon, sicaklik, nem, ruzgar, egim, gun_ofseti=gun)


@router.get("/risk-haritasi", summary="Muğla 0.1° hücrelerinde bugünkü/yarınki model riski (ısı haritası)")
def risk_haritasi_endpoint(gun: int = Query(0, ge=0, le=1),
                           tarih: str | None = Query(None, examples=["2021-08-03"],
                                                     description="Geçmiş gün (2019-2024, Mayıs-Ekim) — demo/geri "
                                                                 "oynatma. Verilirse canlı hava yerine veri seti kullanılır.")):
    from risk_modeli import gecmis_risk_haritasi, risk_haritasi
    if tarih:  # Sultan — geçmiş gün geri oynatma (sezon dışı demolar için)
        try:
            hucreler = gecmis_risk_haritasi(tarih)
        except ValueError as e:
            _hata(400, "GECERSIZ_TARIH", str(e))
        except RuntimeError as e:
            _hata(503, "MODEL_YOK", str(e))
        return {"hucre_boyutu_derece": 0.1, "hucre_sayisi": len(hucreler), "tarih": tarih, "kaynak": "veri_seti",
                "gercek_yangin_sayisi": sum(h["gercek_yangin"] for h in hucreler), "hucreler": hucreler,
                "not": "Geçmiş gün geri oynatması: model o günün gerçek hava/FWI değerleriyle çalıştırıldı. "
                       "gercek_yangin = o gün hücrede uydunun gördüğü yeni yangın. O gün yangını zaten süren hücreler "
                       "veri setinde olmadığı için listede yer almaz."}
    try:
        hucreler = risk_haritasi(gun)
    except RuntimeError as e:
        _hata(503, "MODEL_YOK", str(e))
    except Exception as e:  # canlı hava servisi
        logger.exception("risk haritası")
        _hata(502, "DIS_SERVIS_HATASI", f"Hava servisi yanıt vermedi: {type(e).__name__}")
    return {"hucre_boyutu_derece": 0.1, "hucre_sayisi": len(hucreler), "hucreler": hucreler,
            "not": "olasilik = o gün hücrede yeni yangın tespiti olasılığı (kalibre). Mayıs-Ekim dışında "
                   "model kapsam dışıdır (kapsam_disi_mevsim=true); değerler yalnızca bilgi amaçlıdır."}


@router.get("/model-karti", summary="Risk modeli v1 kartı: özellikler, metrikler, kapsam")
def model_karti():
    yol = os.path.join(os.path.dirname(__file__), "..", "data-processing", "modeller", "risk_model_v1.json")
    if not os.path.exists(yol):
        _hata(404, "MODEL_YOK", "Model henüz eğitilmedi (data-processing/model_egitimi.py)")
    with open(yol, encoding="utf-8") as f:
        return json.load(f)
