"""AteşKes — Risk modeli servisi (Ay 3 Hafta 12).

Sultan. Eğitilmiş modeli (modeller/risk_model_v1.joblib) yükler ve canlı tahmin üretir.
Model yoksa, nokta model kapsamı (Muğla bbox, Mayıs-Ekim) dışındaysa ya da hava verisi
alınamazsa KURAL TABANLI skora (hesaplamalar.risk_skoru) düşer — servis hiçbir zaman boş dönmez,
ve her yanıtta hangi yöntemin kullanıldığı `yontem` alanında yazar.

FWI bileşenleri günlük zincir olduğundan bugünün değeri için geçmiş günler gerekir:
Open-Meteo forecast API'sinden past_days=92 ile son 3 ay + 2 günlük tahmin çekilir.
"""
from __future__ import annotations

import math
import os
import time
from datetime import date
from functools import lru_cache

import numpy as np
import pandas as pd

from fwi import BASLANGIC, effis_sinifi, fwi_gun
from hesaplamalar import risk_skoru
from veri_seti import BBOX, CIKTI, HUCRE, METEO_DEGISKENLER, SEZON

KLASOR = os.path.dirname(os.path.abspath(__file__))
MODEL_YOLU = os.path.join(KLASOR, "modeller", "risk_model_v1.joblib")
TAHMIN_URL = "https://api.open-meteo.com/v1/forecast"
ONBELLEK_SN = 3 * 3600


@lru_cache(maxsize=1)
def model_yukle():
    if not os.path.exists(MODEL_YOLU):
        return None
    import joblib
    import model_egitimi  # noqa: F401  (KalibreModel sınıfının unpickle edilebilmesi için)
    try:
        return joblib.load(MODEL_YOLU)
    except Exception as e:  # bozuk/uyumsuz dosya → kural tabanlı yedek devreye girer
        import logging
        logging.getLogger("ateskes.risk").warning("model yüklenemedi: %s", e)
        return None


@lru_cache(maxsize=1)
def hucreler() -> pd.DataFrame | None:
    yol = os.path.join(CIKTI, "hucreler.csv")
    return pd.read_csv(yol) if os.path.exists(yol) else None


def hucre_bul(lat: float, lon: float) -> dict | None:
    h = hucreler()
    if h is None:
        return None
    min_lat, min_lon, max_lat, max_lon = BBOX
    if not (min_lat <= lat < max_lat and min_lon <= lon < max_lon):
        return None
    s, c = int((lat - min_lat) // HUCRE), int((lon - min_lon) // HUCRE)
    r = h[(h.satir == s) & (h.sutun == c)]
    return None if r.empty else r.iloc[0].to_dict()


# ---------------------------------------------------------------------------
# Hava + FWI zinciri (canlı)
# ---------------------------------------------------------------------------
_hava_onbellek: dict = {}


def hava_ve_fwi(noktalar: list[tuple[float, float]]) -> dict[tuple[float, float], pd.DataFrame]:
    """Her nokta için son 92 gün + 2 gün tahmin; FWI bileşenleri ve yağışsız gün sayısı eklenmiş."""
    import requests
    simdi = time.time()
    sonuc, eksik = {}, []
    for n in noktalar:
        kayit = _hava_onbellek.get(n)
        if kayit and simdi - kayit[0] < ONBELLEK_SN:
            sonuc[n] = kayit[1]
        else:
            eksik.append(n)
    for k in range(0, len(eksik), 50):
        grup = eksik[k:k + 50]
        params = {"latitude": ",".join(str(a) for a, _ in grup), "longitude": ",".join(str(b) for _, b in grup),
                  "daily": ",".join(METEO_DEGISKENLER), "past_days": 92, "forecast_days": 2, "timezone": "Europe/Istanbul"}
        yanit = None
        for deneme in range(2):   # servis yoğunken yavaşlayabiliyor (429 / 15+ sn): bir kez daha dene
            try:
                r = requests.get(TAHMIN_URL, timeout=60, params=params)
                r.raise_for_status()
                yanit = r.json()
                break
            except requests.RequestException:
                if deneme == 1:
                    # Son çare: önbellekteki ESKİ veriyi kullan (varsa), yoksa hatayı yukarı ilet
                    eski = {n: _hava_onbellek[n][1] for n in grup if n in _hava_onbellek}
                    if len(eski) == len(grup):
                        sonuc.update(eski)
                        break
                    raise
                time.sleep(3)
        if yanit is None:
            continue
        yanit = yanit if isinstance(yanit, list) else [yanit]
        for n, j in zip(grup, yanit):
            d = pd.DataFrame(j["daily"]).rename(columns={
                "time": "tarih", "temperature_2m_max": "sicaklik_maks", "relative_humidity_2m_min": "nem_min",
                "wind_speed_10m_mean": "ruzgar_ort", "wind_speed_10m_max": "ruzgar_maks", "precipitation_sum": "yagis"})
            d["tarih"] = pd.to_datetime(d["tarih"])
            d = fwi_zinciri(d)
            _hava_onbellek[n] = (simdi, d)
            sonuc[n] = d
    return sonuc


def fwi_zinciri(d: pd.DataFrame) -> pd.DataFrame:
    """Günlük tabloya FWI bileşenlerini ve yağışsız gün sayısını ekler (eksik değerler makul varsayılanla)."""
    d = d.sort_values("tarih").copy()
    durum, sayac, satirlar = dict(BASLANGIC), 0, []
    for r in d.itertuples():
        T = r.sicaklik_maks if pd.notna(r.sicaklik_maks) else 20.0
        H = r.nem_min if pd.notna(r.nem_min) else 50.0
        W = r.ruzgar_ort if pd.notna(r.ruzgar_ort) else 10.0
        P = r.yagis if pd.notna(r.yagis) else 0.0
        f = fwi_gun(durum, T, H, W, P, r.tarih.month)
        durum = {"ffmc": f.ffmc, "dmc": f.dmc, "dc": f.dc}
        sayac = 0 if P >= 1.0 else sayac + 1
        satirlar.append((f.ffmc, f.dmc, f.dc, f.isi, f.bui, f.fwi, sayac))
    d[["ffmc", "dmc", "dc", "isi", "bui", "fwi", "yagissiz_gun"]] = np.array(satirlar)
    return d


def ozellik_satiri(hucre: dict, gun: pd.Series) -> dict:
    doy = gun["tarih"].day_of_year
    s = {k: gun[k] for k in ("sicaklik_maks", "nem_min", "ruzgar_ort", "ruzgar_maks", "yagis", "yagissiz_gun",
                             "ffmc", "dmc", "dc", "isi", "bui", "fwi")}
    s.update({k: hucre[k] for k in ("yukseklik_ort", "egim_ort", "egim_p90", "oran_agac", "oran_maki", "oran_cayir",
                                     "oran_tarim", "oran_yerlesim", "yakit_ort")})
    s["yil_gunu_sin"] = math.sin(2 * math.pi * doy / 365)
    s["yil_gunu_cos"] = math.cos(2 * math.pi * doy / 365)
    return s


def seviye(olasilik: float, taban: float) -> str:
    """Göreli risk: model olasılığı / eğitim taban oranı. Mutlak olasılıklar küçük olduğu için
    kullanıcıya oran üzerinden 5 seviye gösterilir."""
    kat = olasilik / taban if taban > 0 else 0
    for esik, ad in ((8, "çok yüksek"), (4, "yüksek"), (2, "orta"), (0.75, "düşük")):
        if kat >= esik:
            return ad
    return "çok düşük"


def kural_seviyesi(skor: float) -> str:
    for esik, ad in ((0.8, "çok yüksek"), (0.6, "yüksek"), (0.4, "orta"), (0.2, "düşük")):
        if skor >= esik:
            return ad
    return "çok düşük"


# ---------------------------------------------------------------------------
# Genel arayüz
# ---------------------------------------------------------------------------
def risk_tahmini(lat: float, lon: float, sicaklik=None, nem=None, ruzgar=None, egim=None,
                 gun_ofseti: int = 0) -> dict:
    """Tek nokta için risk. gun_ofseti: 0 bugün, 1 yarın.

    sicaklik/nem/ruzgar/egim verilirse ve model kullanılamıyorsa kural tabanlı skor bunlarla hesaplanır.
    """
    model = model_yukle()
    hucre = hucre_bul(lat, lon)
    neden = None
    if model is None:
        neden = "model dosyası yok (python model_egitimi.py)"
    elif hucre is None:
        neden = "nokta model kapsamı (Muğla bbox) dışında"
    elif not (SEZON[0] <= (date.today().month) <= SEZON[1]):
        neden = "model yalnızca Mayıs-Ekim için doğrulandı"
    if neden is None:
        try:
            tablo = hava_ve_fwi([(round(lat, 3), round(lon, 3))])[(round(lat, 3), round(lon, 3))]
            bugun = pd.Timestamp(date.today()) + pd.Timedelta(days=gun_ofseti)
            gun = tablo[tablo.tarih == bugun].iloc[0]
            X = pd.DataFrame([ozellik_satiri(hucre, gun)])
            p = float(model.olasilik(X)[0])
            import json
            with open(MODEL_YOLU.replace(".joblib", ".json"), encoding="utf-8") as f:
                taban = json.load(f)["egitim_taban_oran"]
            return {"yontem": "model_v1", "olasilik": round(p, 5), "goreli_risk": round(p / taban, 2),
                    "seviye": seviye(p, taban), "fwi": round(float(gun.fwi), 1), "fwi_sinifi": effis_sinifi(gun.fwi),
                    "tarih": str(bugun.date()), "hucre_id": hucre["hucre_id"],
                    "hava": {k: round(float(gun[k]), 1) for k in ("sicaklik_maks", "nem_min", "ruzgar_maks", "yagis")}}
        except Exception as e:  # ağ hatası vb. → kural tabanlı
            neden = f"canlı hava alınamadı ({type(e).__name__})"
    # --- kural tabanlı yedek ---
    ek = {}
    if None in (sicaklik, nem, ruzgar) and "canlı hava" not in neden:
        # Parametre verilmediyse canlı havayı kendimiz çekmeyi deneriz (FWI de bilgi olarak eklenir)
        try:
            n = (round(lat, 3), round(lon, 3))
            tablo = hava_ve_fwi([n])[n]
            bugun = pd.Timestamp(date.today()) + pd.Timedelta(days=gun_ofseti)
            gun = tablo[tablo.tarih == bugun].iloc[0]
            sicaklik, nem, ruzgar = float(gun.sicaklik_maks), float(gun.nem_min), float(gun.ruzgar_maks)
            ek = {"fwi": round(float(gun.fwi), 1), "fwi_sinifi": effis_sinifi(gun.fwi), "tarih": str(bugun.date()),
                  "hava": {"sicaklik_maks": round(sicaklik, 1), "nem_min": round(nem, 1), "ruzgar_maks": round(ruzgar, 1)}}
        except Exception:
            pass
    if None in (sicaklik, nem, ruzgar):
        return {"yontem": "yok", "neden": neden, "seviye": None,
                "not": "Kural tabanlı skor için sicaklik, nem, ruzgar parametreleri gerekli."}
    e = egim if egim is not None else (hucre["egim_ort"] if hucre else 10.0)
    sk = risk_skoru(sicaklik, ruzgar, nem, e)
    return {"yontem": "kural_v2", "neden": neden, "skor": sk, "seviye": kural_seviyesi(sk)} | ek


@lru_cache(maxsize=1)
def _gecmis_veri() -> pd.DataFrame:
    from veri_seti import veri_seti_yukle
    return veri_seti_yukle()


def gecmis_risk_haritasi(tarih: str) -> list[dict]:
    """Geçmiş bir gün (2019-2024, Mayıs-Ekim) için tüm hücrelerin model riski — demo/geri oynatma.

    Canlı tahmin yalnızca yangın sezonunda modeli kullanır; sezon dışında (ör. kış aylarındaki sunum)
    modelin gerçek bir günde nasıl davrandığını göstermek için eğitim veri setindeki o günün özellikleri kullanılır.
    O gün gerçekten yeni yangın çıkan hücreler `gercek_yangin=True` ile işaretlenir.
    """
    model = model_yukle()
    if model is None:
        raise RuntimeError("Model dosyası yok: önce model_egitimi.py çalıştırılmalı.")
    d = _gecmis_veri()
    gun = pd.Timestamp(tarih)
    x = d[d.tarih == gun]
    if x.empty:
        ilk, son = d.tarih.min().date(), d.tarih.max().date()
        raise ValueError(f"{gun.date()} veri setinde yok (kapsam {ilk} – {son}, yalnızca Mayıs-Ekim).")
    from veri_seti import OZELLIKLER
    p = model.olasilik(x[list(OZELLIKLER)])
    import json
    with open(MODEL_YOLU.replace(".joblib", ".json"), encoding="utf-8") as f:
        taban = json.load(f)["egitim_taban_oran"]
    return [{"hucre_id": r.hucre_id, "lat": float(r.lat), "lon": float(r.lon),
             "olasilik": round(float(pi), 5), "goreli_risk": round(float(pi) / taban, 2),
             "seviye": seviye(float(pi), taban), "fwi": round(float(r.fwi), 1), "gercek_yangin": bool(r.hedef)}
            for r, pi in zip(x.itertuples(), p)]


def risk_haritasi(gun_ofseti: int = 0) -> list[dict]:
    """Tüm kara hücreleri için bugünün (veya yarının) model riski — ısı haritası için."""
    model = model_yukle()
    h = hucreler()
    if model is None or h is None:
        raise RuntimeError("Model veya hücre tablosu yok: önce veri_seti.py ve model_egitimi.py çalıştırılmalı.")
    noktalar = list({(r.hava_lat, r.hava_lon) for r in h.itertuples()})
    tablolar = hava_ve_fwi(noktalar)
    bugun = pd.Timestamp(date.today()) + pd.Timedelta(days=gun_ofseti)
    satirlar, meta = [], []
    for r in h.to_dict("records"):
        t = tablolar[(r["hava_lat"], r["hava_lon"])]
        g = t[t.tarih == bugun]
        if g.empty:
            continue
        satirlar.append(ozellik_satiri(r, g.iloc[0]))
        meta.append((r, float(g.iloc[0].fwi)))
    p = model.olasilik(pd.DataFrame(satirlar))
    import json
    with open(MODEL_YOLU.replace(".joblib", ".json"), encoding="utf-8") as f:
        taban = json.load(f)["egitim_taban_oran"]
    return [{"hucre_id": r["hucre_id"], "lat": r["lat"], "lon": r["lon"], "olasilik": round(float(pi), 5),
             "goreli_risk": round(float(pi) / taban, 2), "seviye": seviye(float(pi), taban), "fwi": round(fw, 1),
             "kapsam_disi_mevsim": not (SEZON[0] <= bugun.month <= SEZON[1])}
            for (r, fw), pi in zip(meta, p)]
