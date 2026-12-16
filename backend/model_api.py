"""AteşKes — Model servisleri (Ay 3 · Hafta 9-12, Esma).

Sultan'ın modellerini (risk_modeli.py → risk_model_v1, yayilim.py) sözleşmeli,
sürümlü ve kayıtlı servisler olarak sunar.

| Plan maddesi                                             | Burada                                       |
|----------------------------------------------------------|----------------------------------------------|
| H9  Model endpointlerinin giriş/çıkış şeması             | semalar.RiskIstegi / YayilimIstegi / ModelYaniti |
| H9  Zaman ve konum standardı                              | zaman_damgasi saat dilimli zorunlu → UTC; lat/lon aralık kontrolü |
| H9  Model/veri sürüm bilgisini kaydet                     | her yanıtta meta + model_sonuclari tablosu   |
| H10 Yayılım tahmin endpointi                              | POST /model/yayilim                          |
| H10 Model girdilerinde zaman damgası zorunlu              | eksikse 422                                  |
| H10 Servis gecikmesini ölç                                | meta.hesaplama_ms + /metrikler               |
| H11 Eksik/bozuk girdilere güvenli hata                    | 422 GECERSIZ_GIRDI / MODEL_ZAMAN_KAPSAMI_DISI, yığın izi sızmaz |
| H11 Model sürümü response metadata'sında                  | meta.model_surumu, meta.model_olusturma      |
| H12 Sonuçları DB'ye kaydet                                | model_sonuclari tablosu, GET /model/gecmis   |
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query

from semalar import HATA_YANITLARI, ModelYaniti, RiskIstegi, YayilimIstegi
from surumler import API_SURUMU, model_bilgisi, surum_ozeti, veri_surumu
from veritabani import model_sonuclari_getir, model_sonucu_kaydet, veritabani_baglan

logger = logging.getLogger("ateskes.model")
router = APIRouter(prefix="/model", tags=["Model servisleri (Esma · Ay 3)"])
TURKIYE = timezone(timedelta(hours=3))  # Türkiye 2016'dan beri sabit UTC+3


def _meta(t0: float, yontem: str | None, kayit_id: int | None = None) -> dict:
    m = model_bilgisi()
    return {"api_surumu": API_SURUMU, "veri_surumu": veri_surumu(),
            "yanit_zamani": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "hesaplama_ms": round((time.perf_counter() - t0) * 1000, 1),
            "model_surumu": m.get("model_surumu"), "model_olusturma": m.get("model_olusturma"),
            "yontem": yontem, "kayit_id": kayit_id}


def _kaydet(tur, istek, sonuc, t0, yontem, lat, lon, hedef_zaman) -> int | None:
    try:
        conn = veritabani_baglan()
        try:
            return model_sonucu_kaydet(conn, tur, lat, lon, hedef_zaman, yontem, model_bilgisi().get("model_surumu"),
                                       veri_surumu(), (time.perf_counter() - t0) * 1000, istek, sonuc)
        finally:
            conn.close()
    except Exception:  # kayıt başarısız olsa bile tahmin kullanıcıya dönmeli
        logger.exception("Model sonucu kaydedilemedi")
        return None


@router.get("/surum", summary="API, model ve veri sürümleri")
def surum():
    return surum_ozeti()


@router.post("/risk", response_model=ModelYaniti, responses=HATA_YANITLARI,
             summary="Yangın çıkma riski (model_v1, kapsam dışında kural tabanlı yedek)")
def model_risk(istek: RiskIstegi):
    t0 = time.perf_counter()
    yerel_gun = istek.zaman_damgasi.astimezone(TURKIYE).date()
    ofset = (yerel_gun - date.today()).days
    if ofset not in (0, 1):
        raise HTTPException(422, {"kod": "MODEL_ZAMAN_KAPSAMI_DISI",
                                  "mesaj": "Risk modeli yalnızca bugün ve yarın için tahmin üretir.",
                                  "detay": {"istenen_gun": str(yerel_gun), "bugun": str(date.today())}})
    from risk_modeli import risk_tahmini  # Sultan
    try:
        sonuc = risk_tahmini(istek.lat, istek.lon, istek.sicaklik, istek.nem, istek.ruzgar_hizi, istek.egim_derece,
                             gun_ofseti=ofset)
    except Exception as e:
        logger.exception("risk_tahmini başarısız")
        raise HTTPException(503, {"kod": "MODEL_HATASI", "mesaj": f"Model çalıştırılamadı ({type(e).__name__})."})
    if sonuc.get("yontem") == "yok":
        raise HTTPException(422, {"kod": "EKSIK_GIRDI", "mesaj": sonuc.get("not", "Girdi eksik."),
                                  "detay": {"neden": sonuc.get("neden"),
                                            "gerekli": ["sicaklik", "nem", "ruzgar_hizi"]}})
    istek_d = istek.model_dump(mode="json")
    kayit_id = (_kaydet("risk", istek_d, sonuc, t0, sonuc.get("yontem"), istek.lat, istek.lon, istek_d["zaman_damgasi"])
                if istek.kaydet else None)
    return {"istek": istek_d, "sonuc": sonuc, "meta": _meta(t0, sonuc.get("yontem"), kayit_id)}


@router.post("/yayilim", response_model=ModelYaniti, responses=HATA_YANITLARI,
             summary="Yayılım yönü ve hızı + belirsizlik bandı + tahmini çevre (GeoJSON)")
def model_yayilim(istek: YayilimIstegi):
    t0 = time.perf_counter()
    from hesaplamalar import aciyi_yone_cevir, ruzgar_egime_uyumlu_mu, yayilma_hizi_belirle
    from yayilim import TehditAlani, YanginNoktasi

    egim, yukari, yakit, egim_kaynagi = istek.egim_derece, istek.yukari_yon_derece, 1.0, "istek"
    arazi = None
    try:
        from senaryolar import pilot
        p = pilot()
        if p.dem.icinde_mi(istek.lat, istek.lon):
            if egim is None:
                egim, egim_kaynagi = round(float(p.dem.egim_al(istek.lat, istek.lon)), 1), "pilot_dem"
                if yukari is None and egim >= 2:
                    yukari = round(float(p.dem.yukari_yon_al(istek.lat, istek.lon)))
            if p.arazi is not None:
                arazi = p.arazi
                yakit = round(p.arazi.yakit_orani(istek.lat, istek.lon, 150), 2)
    except Exception:
        logger.warning("Pilot veri yüklenemedi; eğim/yakıt varsayılanla hesaplanıyor")
    if egim is None:
        egim, egim_kaynagi = 0.0, "varsayilan(0)"

    y = YanginNoktasi(lat=istek.lat, lon=istek.lon, ruzgar_hizi=istek.ruzgar_hizi, ruzgar_yonu=istek.ruzgar_yonu,
                      sicaklik=istek.sicaklik, nem=istek.nem, egim_derece=egim,
                      yukari_yon=yukari if egim > 0 else None, yakit=yakit, ad="istek")
    tehdit = TehditAlani([y], arazi=arazi)
    bas = y.bas_yonu()
    bas_hiz = y.yayilma_hizi(bas)
    arka_hiz = min(y.yayilma_hizi(b) for b in range(0, 360, 5))
    uyumlu = yukari is not None and ruzgar_egime_uyumlu_mu(istek.ruzgar_yonu, yukari)
    b = tehdit.belirsizlik
    cevre = []
    for saat in istek.ufuk_saat:
        for ad, carpan in (("tahmini_cevre", 1.0), ("tahmini_cevre_kotu", 1 + b)):
            for halka in tehdit.tahmini_cevre(saat, carpan=carpan):
                cevre.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [halka]},
                              "properties": {"katman": ad, "saat": saat}})
    sonuc = {
        "bas_yonu_derece": bas, "bas_yonu": aciyi_yone_cevir(bas),
        "bas_yayilma_m_sa": round(bas_hiz), "arka_yayilma_m_sa": round(arka_hiz),
        "yayilma_hizi": yayilma_hizi_belirle(istek.ruzgar_hizi, egim, uyumlu),
        "ruzgar_egime_uyumlu": uyumlu,
        "belirsizlik": {"goreli": b, "bas_alt_m_sa": round(bas_hiz * (1 - b)), "bas_ust_m_sa": round(bas_hiz * (1 + b))},
        "risk_skoru": y.risk, "egim_derece": egim, "egim_kaynagi": egim_kaynagi, "yukari_yon_derece": yukari,
        "yakit_orani": yakit,
        "tahmini_cevre": {"type": "FeatureCollection", "features": cevre},
    }
    istek_d = istek.model_dump(mode="json")
    ozet = {k: v for k, v in sonuc.items() if k != "tahmini_cevre"}
    kayit_id = (_kaydet("yayilim", istek_d, ozet, t0, "yayilim_v2", istek.lat, istek.lon, istek_d["zaman_damgasi"])
                if istek.kaydet else None)
    return {"istek": istek_d, "sonuc": sonuc, "meta": _meta(t0, "yayilim_v2", kayit_id)}


@router.get("/gecmis", summary="Kaydedilmiş model sonuçları (en yeni önce)")
def model_gecmis(tur: str | None = Query(None, pattern="^(risk|yayilim)$"), limit: int = Query(20, ge=1, le=200)):
    conn = veritabani_baglan()
    try:
        kayitlar = model_sonuclari_getir(conn, tur, limit)
    finally:
        conn.close()
    return {"toplam": len(kayitlar), "veri": kayitlar}
