"""AteşKes — Rota / tahliye / senaryo endpoint'leri (Ay 4-5).

Sultan'ın data-processing/ modüllerini (rota.py, tahliye.py, yayilim.py,
senaryolar.py) FastAPI'ye bağlar. main.py'de tek satırla eklenir:
    from rota_api import router as rota_router
    app.include_router(rota_router)

Yangın kaynağı iki türlü verilebilir:
  * ?senaryo=yuksek_risk  → senaryolar.py'deki tekrarlanabilir pilot senaryo (demo için)
  * parametre yoksa       → veritabanındaki gerçek FIRMS noktalarından pilot bölgedekiler
Şu an yalnızca pilot bölge (Marmaris) yol ağı yüklü; bbox dışı istek 400 döner.
"""
import os
import sys
import json
import logging
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "data-processing"))
from hesaplamalar import YON_ACISI  # noqa: E402
from rota import ARAC_PROFILLERI, rotalari_karsilastir  # noqa: E402
from senaryolar import CIKTI, SENARYOLAR, _yanginlari_kur, pilot, senaryo_calistir  # noqa: E402
from tahliye import mudahale_plani, tahliye_listesi  # noqa: E402
from yayilim import TehditAlani, YanginNoktasi  # noqa: E402

logger = logging.getLogger("ateskes.rota")
router = APIRouter(tags=["Rota & Tahliye (Sultan)"])


def _bbox_kontrol(*noktalar):
    p = pilot()
    min_lat, min_lon, max_lat, max_lon = p.meta["bbox"]
    for lat, lon in noktalar:
        if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
            raise HTTPException(400, f"Nokta ({lat}, {lon}) pilot bölge dışında. Pilot bbox: {p.meta['bbox']}")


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


def _yanginlar(senaryo: str | None) -> list[YanginNoktasi]:
    if senaryo:
        if senaryo not in SENARYOLAR or "temel" in SENARYOLAR[senaryo]:
            raise HTTPException(404, f"Senaryo yok veya dinamik: {senaryo}. Seçenekler: {list(SENARYOLAR)}")
        return _yanginlari_kur(pilot(), SENARYOLAR[senaryo])
    y = _db_yanginlari()
    if not y:
        raise HTTPException(404, "Pilot bölgede aktif yangın kaydı yok. Demo için ?senaryo=yuksek_risk kullanın.")
    return y


@lru_cache(maxsize=16)
def _tehdit_onbellek(senaryo: str | None):
    return TehditAlani(_yanginlar(senaryo), arazi=pilot().arazi)


def _tehdit(senaryo):
    # Senaryolar sabit → önbellekten; gerçek veri her istekte taze
    return _tehdit_onbellek(senaryo) if senaryo else TehditAlani(_yanginlar(None), arazi=pilot().arazi)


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
        raise HTTPException(404, f"Senaryo yok: {senaryo_id}")
    yol = os.path.join(CIKTI, f"{senaryo_id}.geojson")
    if yeniden_hesapla or not os.path.exists(yol):
        senaryo_calistir(senaryo_id, kaydet=True)
    with open(yol, encoding="utf-8") as f:
        return json.load(f)


@router.get("/rota", summary="Yangına ve eğime duyarlı rota + en kısa rotayla karşılaştırma")
def rota(
    bas_lat: float = Query(..., example=36.8616), bas_lon: float = Query(..., example=28.2451),
    hedef_lat: float = Query(..., example=36.8704), hedef_lon: float = Query(..., example=28.2679),
    profil: str = Query("itfaiye", description="itfaiye | tahliye"),
    senaryo: str | None = Query(None, description="Boşsa veritabanındaki gerçek yangınlar kullanılır"),
):
    if profil not in ARAC_PROFILLERI:
        raise HTTPException(400, f"profil: {list(ARAC_PROFILLERI)}")
    _bbox_kontrol((bas_lat, bas_lon), (hedef_lat, hedef_lon))
    k = rotalari_karsilastir(pilot().motor, (bas_lat, bas_lon), (hedef_lat, hedef_lon), _tehdit(senaryo), profil)
    if not k["onerilen"].bulundu:
        return {"bulundu": False, "aciklama": k["onerilen"].aciklama or k["aciklama"]}
    return {
        "bulundu": True,
        "aciklama": k["aciklama"],
        "onerilen": k["onerilen"].geojson({"katman": "rota_onerilen"}),
        "en_kisa": k["en_kisa"].geojson({"katman": "rota_en_kisa"}) if k["en_kisa"].bulundu else None,
    }


@router.get("/tahliye", summary="Kritik alanların tahliye öncelik listesi (güvenlik payıyla)")
def tahliye(senaryo: str | None = Query(None), limit: int = Query(30, ge=1, le=500)):
    p = pilot()
    kayitlar, _ = tahliye_listesi(p.motor, p.noktalar, _tehdit(senaryo), p.toplanma)
    sayim = {d: sum(1 for k in kayitlar if k.durum == d) for d in ("ACIL", "HAZIRLIK", "IZLE")}
    return {"sayim": sayim, "toplam": len(kayitlar), "veri": [k.sozluk() for k in kayitlar[:limit]]}


@router.get("/mudahale", summary="En uygun itfaiye istasyonundan yangının arka tarafına rota")
def mudahale(senaryo: str | None = Query(None)):
    p = pilot()
    yanginlar = _yanginlar(senaryo)
    tehdit = _tehdit(senaryo)
    # En riskli yangına müdahale
    hedef = max(yanginlar, key=lambda y: y.risk)
    m = mudahale_plani(p.motor, hedef, tehdit, p.itfaiyeler)
    if not m.get("bulundu"):
        return m
    return {k: v for k, v in m.items() if k != "rota"} | {"rota": m["rota"].geojson({"katman": "rota_mudahale"})}


@router.get("/tehdit-izgarasi", summary="Isı haritası için tehdit ızgarası [[lat, lon, tehdit], ...]")
def tehdit_izgarasi(senaryo: str | None = Query(None), adim: int = Query(50, ge=10, le=120)):
    p = pilot()
    tehdit = _tehdit(senaryo)
    return {"bbox": p.meta["bbox"], "noktalar": tehdit.izgara(*p.meta["bbox"], adim=adim),
            "tahmini_cevre_1sa": tehdit.tahmini_cevre(1), "tahmini_cevre_3sa": tehdit.tahmini_cevre(3)}


# ---------------------------------------------------------------------------
# Risk modeli (Ay 3 · Hafta 12)
# ---------------------------------------------------------------------------
@router.get("/risk", summary="Bir noktanın yangın çıkma riski (model_v1; kapsam dışıysa kural tabanlı yedek)")
def risk(lat: float = Query(..., example=37.03), lon: float = Query(..., example=28.35),
         gun: int = Query(0, ge=0, le=1, description="0 bugün, 1 yarın"),
         sicaklik: float | None = None, nem: float | None = None, ruzgar: float | None = None,
         egim: float | None = None):
    from risk_modeli import risk_tahmini
    return risk_tahmini(lat, lon, sicaklik, nem, ruzgar, egim, gun_ofseti=gun)


@router.get("/risk-haritasi", summary="Muğla 0.1° hücrelerinde bugünkü/yarınki model riski (ısı haritası)")
def risk_haritasi_endpoint(gun: int = Query(0, ge=0, le=1),
                           tarih: str | None = Query(None, example="2021-08-03",
                                                     description="Geçmiş gün (2019-2024, Mayıs-Ekim) — demo/geri "
                                                                 "oynatma. Verilirse canlı hava yerine veri seti kullanılır.")):
    from risk_modeli import gecmis_risk_haritasi, risk_haritasi
    if tarih:
        try:
            hucreler = gecmis_risk_haritasi(tarih)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except RuntimeError as e:
            raise HTTPException(503, str(e))
        return {"hucre_boyutu_derece": 0.1, "hucre_sayisi": len(hucreler), "tarih": tarih, "kaynak": "veri_seti",
                "gercek_yangin_sayisi": sum(h["gercek_yangin"] for h in hucreler), "hucreler": hucreler,
                "not": "Geçmiş gün geri oynatması: model o günün gerçek hava/FWI değerleriyle çalıştırıldı. "
                       "gercek_yangin = o gün hücrede uydunun gördüğü yeni yangın. O gün yangını zaten süren hücreler "
                       "veri setinde olmadığı için listede yer almaz."}
    try:
        hucreler = risk_haritasi(gun)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception as e:  # canlı hava servisi
        logger.exception("risk haritası")
        raise HTTPException(502, f"Hava servisi yanıt vermedi: {type(e).__name__}")
    return {"hucre_boyutu_derece": 0.1, "hucre_sayisi": len(hucreler), "hucreler": hucreler,
            "not": "olasilik = o gün hücrede yeni yangın tespiti olasılığı (kalibre). Mayıs-Ekim dışında "
                   "model kapsam dışıdır (kapsam_disi_mevsim=true); değerler yalnızca bilgi amaçlıdır."}


@router.get("/model-karti", summary="Risk modeli v1 kartı: özellikler, metrikler, kapsam")
def model_karti():
    yol = os.path.join(os.path.dirname(__file__), "..", "data-processing", "modeller", "risk_model_v1.json")
    if not os.path.exists(yol):
        raise HTTPException(404, "Model henüz eğitilmedi (data-processing/model_egitimi.py)")
    with open(yol, encoding="utf-8") as f:
        return json.load(f)
