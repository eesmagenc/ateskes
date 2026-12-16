"""AteşKes API — FastAPI uygulaması (Esma: veri çekme & backend).

    cd backend
    uvicorn main:app --reload          # http://127.0.0.1:8000/docs

Yapı (Ay 2 · Hafta 5'te modüllere ayrıldı):
    ayarlar.py        ortam değişkenleri (tek yer)
    http_istemci.py   dış servis istemcisi: timeout, retry, hız sınırı, log, ham kayıt
    kaynaklar/        FIRMS, Open-Meteo, yükseklik, OSM servis modülleri
    pipeline.py       tek komutla veri hattı (FIRMS → yükseklik → hava → hesap → DB)
    veritabani.py     SQLite şeması + CRUD (Sudenur'un CRUD imzaları korunuyor)
    izleme.py         loglama, istek kimliği, süre ölçümü, standart hata yanıtları
    semalar.py        Pydantic giriş/çıkış şemaları (API sözleşmesi)
    model_api.py      model servisleri (risk, yayılım) — Ay 3
    yol_api.py        yollar, yol ağı, kritik alanlar, dinamik rota izleme — Ay 4
    rota_api.py       Sultan'ın rota/tahliye/senaryo/risk endpoint'leri
    surumler.py       API/model/veri sürümleri

Sürümleme (Ay 6 · Hafta 21): tüm endpoint'ler `/v1/...` altında. Ön eksiz yollar
(`/bolgeler` vb.) geriye dönük uyumluluk için çalışmaya devam eder ama dokümanda gizlidir.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ayarlar import PILOT_KLASORU, ayarlar
from izleme import izlemeyi_kur, loglamayi_kur, metrikler
from semalar import HATA_YANITLARI, BolgelerYaniti
from surumler import API_SURUMU, MODEL_KARTI_YOLU, surum_ozeti, veri_surumu
from veritabani import (bolge_getir, en_son_gorulme, iso_oku, meta_oku, son_gorulen_bolgeler,
                        son_kaynak_kayitlari, tum_bolgeleri_getir, veritabani_baglan, yukseklik_onbellek_sayisi)

loglamayi_kur()
logger = logging.getLogger("ateskes.main")

import http_istemci  # noqa: E402
import model_api  # noqa: E402
import ornek_veri  # noqa: E402
import pipeline  # noqa: E402
import rota_api  # noqa: E402  (Sultan — Ay 4-5: /rota, /tahliye, /mudahale, /senaryolar, /risk)
import yol_api  # noqa: E402


@asynccontextmanager
async def yasam_dongusu(app: FastAPI):
    a = ayarlar()
    logger.info("AteşKes API %s başlıyor (ortam=%s, db=%s, firms=%s)", API_SURUMU, a.ortam,
                os.path.basename(a.db_yolu), a.firms_kaynak)
    for eksik in a.eksikler():
        logger.warning("Eksik ayar: %s", eksik)
    veritabani_baglan().close()  # şema/göç başlangıçta bir kez
    if a.isitma:
        # Ay 5 · Hafta 18: ilk kullanıcı isteği soğuk yüklemeyi (pilot graf ~1 sn, model ~4 sn) beklemesin
        threading.Thread(target=_isit, name="isitma", daemon=True).start()
    yield


def _isit():
    t0 = time.perf_counter()
    try:
        from senaryolar import pilot
        pilot()
        from risk_modeli import model_yukle
        model_yukle()
        from kaynaklar.osm import pilot_yol_parcalari
        pilot_yol_parcalari()
        logger.info("Isıtma tamam: pilot veri, model ve yol parçaları %.1f sn'de yüklendi", time.perf_counter() - t0)
    except Exception:
        logger.exception("Isıtma başarısız (istekler yine de çalışır, ilk istek yavaş olur)")
    # Frontend (Sudenur, app.js) açılışta tüm Muğla'nın yollarını istiyor; Overpass bunu 20-40 sn'de veriyor.
    # Sunucu açılırken bir kez çekip önbelleğe alıyoruz ki kullanıcı beklemesin. Hata olursa istek anında yeniden denenir.
    try:
        from kaynaklar.osm import yollar_overpass
        t1 = time.perf_counter()
        n = len(yollar_overpass(FRONTEND_MUGLA_BBOX, 300))
        logger.info("Isıtma: Muğla yolları (%d) %.1f sn'de önbelleğe alındı", n, time.perf_counter() - t1)
    except Exception as e:
        logger.warning("Isıtma: Muğla yolları alınamadı (%s); ilk /yollar isteği yavaş olabilir", type(e).__name__)


# frontend/app.js'in istediği bbox ile aynı olmalı (min_lat, min_lon, max_lat, max_lon)
FRONTEND_MUGLA_BBOX = (36.60, 27.30, 37.35, 29.15)


ETIKETLER = [
    {"name": "Sistem", "description": "Sağlık, sürüm, metrikler"},
    {"name": "Bölgeler (Esma)", "description": "Aktif yangın noktaları: FIRMS + Open-Meteo + eğim + risk/öncelik/tahliye"},
    {"name": "Yol ağı & dinamik rota (Esma · Ay 4)", "description": "Yollar, graf, kritik alanlar, rota izleme"},
    {"name": "Model servisleri (Esma · Ay 3)", "description": "Sözleşmeli, sürümlü, kayıtlı model çağrıları"},
    {"name": "Rota & Tahliye (Sultan)", "description": "A* rota, tahliye listesi, müdahale, senaryolar, risk modeli"},
]

app = FastAPI(
    title="AteşKes API",
    description=("Orman yangını risk tahmini, yayılım, tahliye önceliği ve eğime/yangına duyarlı rota.\n\n"
                 "Bütün hatalar aynı biçimde döner: `{\"hata\": {\"kod\", \"mesaj\", \"detay\"}, \"istek_id\"}`. "
                 "Her yanıtta `X-Istek-Id` ve `X-Isleme-Suresi-Ms` başlıkları vardır."),
    version=API_SURUMU,
    openapi_tags=ETIKETLER,
    lifespan=yasam_dongusu,
)

# -----------------------------------------------------------------------
# CORS — canlıda CORS_KOKENLERI ile frontend adresine sınırlanır
# -----------------------------------------------------------------------
_kokenler = ayarlar().cors_kokenleri
app.add_middleware(
    CORSMiddleware,
    allow_origins=_kokenler,
    allow_credentials=_kokenler != ["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Istek-Id", "X-Isleme-Suresi-Ms"],
)
izlemeyi_kur(app)

sistem = APIRouter(tags=["Sistem"])
bolgeler = APIRouter(tags=["Bölgeler (Esma)"])


# -----------------------------------------------------------------------
# SİSTEM
# -----------------------------------------------------------------------
@sistem.get("/", summary="API çalışıyor mu")
def ana_sayfa():
    return {"durum": "calisiyor", "proje": "AteşKes", "api_surumu": API_SURUMU, "dokuman": "/docs"}


@sistem.get("/saglik", summary="Sağlık kontrolü (Render/Railway health-check bu adresi kullanır)")
def saglik():
    """Dış servislere gitmez, hızlıdır. Veritabanı yazılabilir değilse 503 döner."""
    a = ayarlar()
    kontroller = {}
    try:
        conn = veritabani_baglan()
        conn.execute("SELECT 1").fetchone()
        son = meta_oku(conn, "pipeline_son")
        son_basari = meta_oku(conn, "pipeline_son_basari")
        conn.close()
        kontroller["veritabani"] = "ok"
    except Exception as e:
        kontroller["veritabani"] = f"hata: {type(e).__name__}"
        son = son_basari = None
    kontroller["model_dosyasi"] = "ok" if MODEL_KARTI_YOLU.exists() else "yok (kural tabanlı yedek)"
    kontroller["pilot_veri"] = "ok" if (PILOT_KLASORU / "yol_agi.json.gz").exists() else "yok"
    kontroller["ornek_veri"] = "ok" if ornek_veri.DOSYA.exists() else "yok"
    saglikli = kontroller["veritabani"] == "ok"
    govde = {
        "durum": "API çalışıyor" if saglikli else "sorunlu",
        "saglikli": saglikli,
        "ortam": a.ortam,
        "api_surumu": API_SURUMU,
        "veri_surumu": veri_surumu(),
        "kontroller": kontroller,
        "eksik_ayarlar": a.eksikler(),
        "son_veri_guncelleme": {"zaman": (son or {}).get("zaman"), "durum": (son or {}).get("durum"),
                                "son_basarili": (son_basari or {}).get("zaman")},
        "zaman": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return JSONResponse(govde, status_code=200 if saglikli else 503)


@sistem.get("/saglik/kaynaklar", summary="Dış veri kaynaklarının durumu (son çağrılar, hata, süre)")
def kaynak_durumu(limit: int = Query(20, ge=1, le=200)):
    """MAP_KEY asla döndürülmez (Ay 1'deki /debug-firms anahtarı URL içinde gösteriyordu; kaldırıldı)."""
    conn = veritabani_baglan()
    try:
        kayitlar = son_kaynak_kayitlari(conn, limit)
        onbellek = yukseklik_onbellek_sayisi(conn)
        kritik = meta_oku(conn, "kritik_alan_guncelleme")
    finally:
        conn.close()
    a = ayarlar()
    return {"firms": {"anahtar_tanimli": bool(a.map_key), "kaynak": a.firms_kaynak, "bbox": a.firms_bbox},
            "bu_surecteki_cagrilar": http_istemci.istatistikler(),
            "yukseklik_onbellegi_nokta": onbellek, "kritik_alanlar": kritik,
            "son_pipeline_adimlari": kayitlar}


@sistem.get("/surum", summary="API, model ve veri sürümleri")
def surum():
    return surum_ozeti()


@sistem.get("/metrikler", summary="Endpoint başına istek sayısı ve süre dağılımı (p50/p95/maks)")
def metrik_ozeti():
    return {**metrikler.ozet(), "dis_servisler": http_istemci.istatistikler()}


@sistem.post("/pipeline/calistir", summary="Veri hattını elle çalıştır (yönetici)", responses=HATA_YANITLARI)
def pipeline_calistir(limit: int = Query(pipeline.VARSAYILAN_NOKTA_LIMITI, ge=1, le=500),
                      x_yonetici_anahtari: str | None = Header(None)):
    a = ayarlar()
    if a.yonetici_anahtari:
        if x_yonetici_anahtari != a.yonetici_anahtari:
            raise HTTPException(403, {"kod": "YETKISIZ", "mesaj": "X-Yonetici-Anahtari başlığı gerekli."})
    elif a.canli_mi:
        raise HTTPException(403, {"kod": "KAPALI", "mesaj": "Canlıda YONETICI_ANAHTARI tanımlanmadan bu endpoint kapalı."})
    rapor = pipeline.calistir(limit=limit, bekle=False)
    durum = {"mesgul": 409, "basarisiz": 502}.get(rapor["durum"], 200)
    return JSONResponse(rapor, status_code=durum)


@sistem.get("/pipeline/son", summary="Son veri hattı çalıştırmasının raporu")
def pipeline_son():
    return pipeline.son_rapor() or {"durum": "henuz_calismadi"}


# -----------------------------------------------------------------------
# BÖLGELER
# -----------------------------------------------------------------------
FIRMS_PENCERE = timedelta(hours=25)  # son görülmeden bu kadar sonra nokta "aktif" sayılmaz


def _bayat_mi(conn) -> tuple[bool, str | None]:
    son = meta_oku(conn, "pipeline_son_basari")
    zaman = (son or {}).get("zaman")
    d = iso_oku(zaman)
    if d is None:
        return True, None
    return datetime.now(timezone.utc) - d > timedelta(minutes=ayarlar().bolge_tazelik_dk), zaman


@bolgeler.get("/bolgeler", response_model=BolgelerYaniti, responses=HATA_YANITLARI,
              summary="Aktif yangın noktalarını risk/eğim/tahliye bilgisiyle döndürür")
def bolgeler_getir(
    limit: int = Query(20, ge=1, le=500, description="Döndürülecek en çok nokta", examples=[20]),
    min_risk: float = Query(0.0, ge=0.0, le=1.0, description="En düşük risk skoru"),
    max_risk: float = Query(1.0, ge=0.0, le=1.0, description="En yüksek risk skoru"),
    yenile: bool = Query(False, description="Tazelik süresini beklemeden dış servislerden yeniden çek"),
):
    """NASA FIRMS'teki aktif yangın noktaları; her nokta için Open-Meteo havası, yükseklik/eğim ve
    Sultan'ın risk, öncelik, tahliye ve yayılma formülleri.

    Veri DB'den okunur; `BOLGE_TAZELIK_DK` (30 dk) dolmuşsa önce veri hattı çalıştırılır.
    Dış servisler yanıt vermezse son bilinen veri (`kaynak_durumu=onbellek`), DB boşsa
    2021 Marmaris yangınının arşiv verisi (`kaynak_durumu=ornek_veri`) döner."""
    t0 = time.perf_counter()
    if min_risk > max_risk:
        raise HTTPException(400, {"kod": "GECERSIZ_ARALIK", "mesaj": "min_risk, max_risk'ten büyük olamaz."})
    uyari = None
    conn = veritabani_baglan()
    try:
        bayat, son_zaman = _bayat_mi(conn)
        kaynak_durumu = "taze"
        if bayat or yenile:
            rapor = pipeline.calistir(limit=max(limit, pipeline.VARSAYILAN_NOKTA_LIMITI), bekle=False)
            if rapor["durum"] in ("basarili", "kismi"):
                kaynak_durumu, son_zaman = "yenilendi", rapor["zaman"]
                if rapor["durum"] == "kismi":
                    uyari = "Bazı dış servisler eksik yanıt verdi; ilgili alanlar null (bkz. kaynak_hatasi)."
            else:
                kaynak_durumu = "onbellek"
                uyari = rapor.get("mesaj") or "Başka bir güncelleme sürüyor; son bilinen veri gösteriliyor."
        # Aktif nokta = son BAŞARILI FIRMS taramasında görülen nokta. (FIRMS "0 yangın" derse
        # eski noktalar aktif görünmez.) Hiç başarılı tarama kaydı olmayan eski bir DB'de
        # en son görülen kayıtların 25 saatlik penceresi kullanılır.
        if son_zaman:
            kayitlar = son_gorulen_bolgeler(conn, son_zaman)
        elif (en_son := en_son_gorulme(conn)):
            kayitlar = son_gorulen_bolgeler(conn, (iso_oku(en_son) - FIRMS_PENCERE).strftime("%Y-%m-%dT%H:%M:%SZ"))
        else:
            kayitlar = []
    finally:
        conn.close()

    if not kayitlar and ayarlar().ornek_veri_yedegi and kaynak_durumu == "onbellek":
        kayitlar = ornek_veri.yukle()
        kaynak_durumu = "ornek_veri"
        uyari = (f"{uyari} " if uyari else "") + ornek_veri.ACIKLAMA
    elif not kayitlar:
        kaynak_durumu = "bos" if kaynak_durumu != "onbellek" else kaynak_durumu

    secilen = [k for k in kayitlar
               if k.get("risk_skoru") is None or min_risk <= k["risk_skoru"] <= max_risk][:limit]
    for k in secilen:  # Ay 1 alanları (frontend uyumluluğu)
        k.setdefault("acq_date", (k.get("tespit_zamani") or "")[:10])
        k.setdefault("confidence", k.get("guven"))
    return {"toplam_nokta": len(secilen), "veri": secilen,
            "meta": {"api_surumu": API_SURUMU, "veri_surumu": veri_surumu(),
                     "yanit_zamani": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "hesaplama_ms": round((time.perf_counter() - t0) * 1000, 1),
                     "kaynak_durumu": kaynak_durumu, "son_guncelleme": son_zaman, "uyari": uyari}}


@bolgeler.get("/bolgeler/{bolge_id}", responses=HATA_YANITLARI, summary="Tek bölge kaydı")
def tek_bolge(bolge_id: str):
    conn = veritabani_baglan()
    try:
        bolge = bolge_getir(conn, bolge_id)
    finally:
        conn.close()
    if bolge is None:
        bolge = next((k for k in ornek_veri.yukle() if k["bolge_id"] == bolge_id), None)
    if bolge is None:
        raise HTTPException(404, {"kod": "BOLGE_YOK", "mesaj": f"Bölge bulunamadı: {bolge_id}"})
    return bolge


@bolgeler.get("/istatistikler", summary="Özet istatistikler (Sudenur — dashboard)")
def istatistikler_getir():
    conn = veritabani_baglan()
    tum_bolgeler = [b for b in tum_bolgeleri_getir(conn) if b.get("risk_skoru") is not None]
    conn.close()

    if not tum_bolgeler:
        return {
            "toplam_bolge": 0,
            "ortalama_risk": 0,
            "en_yuksek_riskli_3": []
        }

    toplam_bolge = len(tum_bolgeler)
    ortalama_risk = round(sum(b["risk_skoru"] for b in tum_bolgeler) / toplam_bolge, 3)

    en_yuksek_riskli_3 = sorted(tum_bolgeler, key=lambda b: b["risk_skoru"], reverse=True)[:3]
    en_yuksek_riskli_3 = [
        {"bolge_id": b["bolge_id"], "risk_skoru": round(b["risk_skoru"], 3)}
        for b in en_yuksek_riskli_3
    ]

    return {
        "toplam_bolge": toplam_bolge,
        "ortalama_risk": ortalama_risk,
        "en_yuksek_riskli_3": en_yuksek_riskli_3
    }


# -----------------------------------------------------------------------
# Router'lar: /v1 (belgelenen sözleşme) + ön eksiz (geriye dönük uyumluluk, gizli)
# -----------------------------------------------------------------------
for r in (sistem, bolgeler, yol_api.router, model_api.router, rota_api.router):
    app.include_router(r, prefix="/v1")
    app.include_router(r, include_in_schema=False)
