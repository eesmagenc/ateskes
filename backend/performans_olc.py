"""AteşKes — Performans ölçümü (Ay 2 · Hafta 7-8, Ay 3 · Hafta 10, Ay 4 · Hafta 14/16, Ay 5 · Hafta 18).

Esma. İnternet gerektirmez: dış servisler sahte oturumla taklit edilir, rota/tahliye/model
gerçek pilot veriyle (21.888 düğümlü Marmaris yol ağı) çalışır. Çıktı: PERFORMANS_RAPORU.md

    cd backend
    python performans_olc.py            # her endpoint 10 kez
    python performans_olc.py --tekrar 30
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

KLASOR = Path(__file__).resolve().parent
_gecici = tempfile.mkdtemp(prefix="ateskes_perf_")
os.environ.update({"DB_YOLU": os.path.join(_gecici, "perf.db"), "HAM_KAYIT": "0", "ISITMA": "0",
                   "MAP_KEY": "perf-anahtar", "LOG_SEVIYESI": "WARNING"})
sys.path.insert(0, str(KLASOR))
sys.path.insert(0, str(KLASOR / "tests"))

import http_istemci  # noqa: E402
from conftest import SahteOturum  # noqa: E402  (testlerle aynı sahte servisler)


def _ms(f):
    t0 = time.perf_counter()
    r = f()
    return (time.perf_counter() - t0) * 1000, r


def _dagilim(sureler):
    s = sorted(sureler)
    return {"ilk_ms": round(sureler[0], 1), "p50_ms": round(statistics.median(s[1:] or s), 1),
            "p95_ms": round(s[min(len(s) - 1, int(0.95 * len(s)))], 1), "maks_ms": round(s[-1], 1)}


def dis_cagri_karsilastirmasi() -> dict:
    """Ay 1 /bolgeler: her yeni nokta için 1 hava + 1 yükseklik isteği. Şimdi: toplu + önbellek."""
    import pipeline
    from conftest import SahteYanit
    o = SahteOturum()
    http_istemci.oturum = lambda: o
    http_istemci.MIN_ARALIK_SN = {k: 0 for k in http_istemci.MIN_ARALIK_SN}
    satirlar = ["latitude,longitude,acq_date,acq_time,confidence,frp"]
    satirlar += [f"{38 + i * 0.05:.5f},{30 + i * 0.05:.5f},2026-08-14,1200,n,5" for i in range(20)]
    o.senaryo["firms"] = SahteYanit(200, "\n".join(satirlar))
    pipeline.calistir(limit=20)
    ilk = {"firms": o.sayi("firms"), "open_meteo": o.sayi("open-meteo"), "yukseklik": o.sayi("opentopodata")}
    o.cagrilar.clear()
    pipeline.calistir(limit=20)
    ikinci = {"firms": o.sayi("firms"), "open_meteo": o.sayi("open-meteo"), "yukseklik": o.sayi("opentopodata")}
    return {"nokta": 20,
            "ay1": {"firms": 1, "open_meteo": 20, "yukseklik": 20, "toplam": 41,
                    "en_az_sure_sn": 20, "not": "Open-Topo-Data genel API'si 1 istek/sn → 20 yükseklik isteği ≥ 20 sn"},
            "simdi_ilk": {**ilk, "toplam": sum(ilk.values())},
            "simdi_tekrar": {**ikinci, "toplam": sum(ikinci.values())}}


def dem_olcumu() -> dict:
    """Ay 2 · Hafta 7: 'DEM kullanılacaksa çözünürlük, dosya boyutu ve işlem süresini ölç.'"""
    import random

    from ayarlar import PILOT_KLASORU
    from dem import DEM
    yol = PILOT_KLASORU / "dem.npz"
    t, dem = _ms(lambda: DEM.yukle(str(yol)))
    min_lat, min_lon, max_lat, max_lon = dem.bbox
    rnd = random.Random(1)
    noktalar = [(rnd.uniform(min_lat, max_lat), rnd.uniform(min_lon, max_lon)) for _ in range(1000)]
    t_yuk, _ = _ms(lambda: [dem.yukseklik_al(a, b) for a, b in noktalar])
    t_egim_ilk, _ = _ms(lambda: dem.egim_al(*noktalar[0]))
    t_egim, _ = _ms(lambda: [dem.egim_al(a, b) for a, b in noktalar])
    h, w = dem.yukseklik.shape
    from kaynaklar.yukseklik import _pilot_dem_ile
    t_5n, _ = _ms(lambda: [_pilot_dem_ile(a, b) for a, b in noktalar[:200]])
    return {"dosya": "data-processing/veri/pilot_marmaris/dem.npz", "dosya_kb": round(yol.stat().st_size / 1024, 1),
            "boyut_piksel": f"{w} × {h}", "piksel_m": round(dem.piksel_m, 1), "zoom": dem.z,
            "kapsam": [round(x, 4) for x in dem.bbox],
            "alan_km2": round((max_lat - min_lat) * 111.32 * (max_lon - min_lon) * 111.32 * 0.8, 1),
            "bellek_mb": round(dem.yukseklik.nbytes / 1e6, 2), "yukleme_ms": round(t, 1),
            "yukseklik_1000_nokta_ms": round(t_yuk, 1), "egim_turev_hazirlama_ms": round(t_egim_ilk, 1),
            "egim_1000_nokta_ms": round(t_egim, 1), "bes_nokta_200_merkez_ms": round(t_5n, 1),
            "karsilastirma_api": "Open-Topo-Data genel API: 100 konum/istek, 1 istek/sn, 1000 istek/gün → "
                                 "200 merkez (1000 konum) ≥ 10 sn ve günlük kotanın tamamı"}


def endpoint_olcumu(tekrar: int) -> tuple[dict, dict]:
    from fastapi.testclient import TestClient

    import main
    import ornek_veri
    from veritabani import bolge_ekle, meta_yaz, simdi_iso, veritabani_baglan

    # /bolgeler'in "taze" yolu için DB'yi pilot bölgedeki arşiv kayıtlarıyla doldur
    conn = veritabani_baglan()
    zaman = simdi_iso(ms=True)
    for k in ornek_veri.yukle():
        bolge_ekle(conn, {**k, "son_gorulme_zamani": zaman, "guncelleme_zamani": zaman})
    meta_yaz(conn, "pipeline_son_basari", {"zaman": zaman})
    conn.close()

    simdi = datetime.now(timezone.utc).isoformat()
    rota = dict(bas_lat=36.8616, bas_lon=28.2451, hedef_lat=36.8704, hedef_lon=28.2679)
    olcumler = [
        ("GET /v1/saglik", lambda c: c.get("/v1/saglik")),
        ("GET /v1/bolgeler (DB'den, taze)", lambda c: c.get("/v1/bolgeler", params={"limit": 50})),
        ("GET /v1/yollar (pilot)", lambda c: c.get("/v1/yollar", params=dict(min_lat=36.84, min_lon=28.22,
                                                                          max_lat=36.87, max_lon=28.26))),
        ("GET /v1/yol-agi (geojson, tüm pilot)", lambda c: c.get("/v1/yol-agi", params={"limit": 60000})),
        ("GET /v1/kritik-alanlar", lambda c: c.get("/v1/kritik-alanlar")),
        ("GET /v1/rota (yuksek_risk)", lambda c: c.get("/v1/rota", params={**rota, "senaryo": "yuksek_risk"})),
        ("GET /v1/tahliye (yuksek_risk)", lambda c: c.get("/v1/tahliye", params={"senaryo": "yuksek_risk"})),
        ("GET /v1/mudahale (yuksek_risk)", lambda c: c.get("/v1/mudahale", params={"senaryo": "yuksek_risk"})),
        ("GET /v1/tehdit-izgarasi", lambda c: c.get("/v1/tehdit-izgarasi", params={"senaryo": "yuksek_risk"})),
        ("POST /v1/model/risk (kural/model)", lambda c: c.post("/v1/model/risk", json={
            "lat": 37.03, "lon": 28.35, "zaman_damgasi": simdi, "sicaklik": 35, "nem": 20, "ruzgar_hizi": 25,
            "egim_derece": 10})),
        ("POST /v1/model/yayilim", lambda c: c.post("/v1/model/yayilim", json={
            "lat": 36.876, "lon": 28.232, "zaman_damgasi": simdi, "ruzgar_hizi": 35, "ruzgar_yonu": 315,
            "sicaklik": 38, "nem": 18})),
        ("POST /v1/rota/izle", lambda c: c.post("/v1/rota/izle", json={**rota, "senaryo": "yuksek_risk"})),
    ]
    sonuc = {}
    with TestClient(main.app) as c:
        for ad, f in olcumler:
            sureler, durum = [], None
            for _ in range(tekrar):
                ms, r = _ms(lambda: f(c))
                sureler.append(ms)
                durum = r.status_code
            sonuc[ad] = {"durum": durum, **_dagilim(sureler)}
        # Hafta 16: dinamik yeniden değerlendirme
        rid = c.post("/v1/rota/izle", json={**rota, "senaryo": "yuksek_risk"}).json()["id"]
        ms_deg, r = _ms(lambda: c.get(f"/v1/rota/izle/{rid}", params={"senaryo": "dinamik_ruzgar_donusu"}))
        ms_ayni, _ = _ms(lambda: c.get(f"/v1/rota/izle/{rid}", params={"senaryo": "dinamik_ruzgar_donusu"}))
        dinamik = {"yeniden_degerlendirme_ms": round(ms_deg, 1), "durum": r.json()["durum"],
                   "degisiklik_yokken_ms": round(ms_ayni, 1)}
    return sonuc, dinamik


def rapor_yaz(tekrar: int):
    cagri = dis_cagri_karsilastirmasi()
    dem = dem_olcumu()
    uc, dinamik = endpoint_olcumu(tekrar)
    s = ["# AteşKes — Backend Performans Raporu (Esma)", "",
         f"Üretim: `python performans_olc.py --tekrar {tekrar}` · {datetime.now().strftime('%Y-%m-%d %H:%M')} · "
         f"Python {platform.python_version()} · {platform.system()} {platform.machine()}", "",
         "Ölçüm süreç içi (TestClient) yapıldı: ağ gecikmesi yok, dış servisler taklit edildi. Canlı ortamda "
         "dış servis süreleri `/v1/metrikler` → `dis_servisler` altında görülür.", "",
         "## 1. Endpoint süreleri", "",
         "`ilk` = soğuk çağrı (pilot graf/model yükleme dahil; canlıda başlangıçtaki ısıtma bunu karşılar). "
         "p50/p95 ilk çağrı hariç.", "",
         "| Endpoint | Durum | İlk (ms) | p50 (ms) | p95 (ms) | Maks (ms) |", "|---|---|---|---|---|---|"]
    for ad, d in uc.items():
        s.append(f"| {ad} | {d['durum']} | {d['ilk_ms']} | {d['p50_ms']} | {d['p95_ms']} | {d['maks_ms']} |")
    s += ["", f"**Dinamik rota (Hafta 16):** tehdit değişince yeniden değerlendirme {dinamik['yeniden_degerlendirme_ms']} ms "
              f"(sonuç: `{dinamik['durum']}`); tehdit değişmemişse {dinamik['degisiklik_yokken_ms']} ms (hesap yapılmaz).", "",
          "## 2. Dış servis çağrı sayısı — `/bolgeler`, 20 yeni yangın noktası (Hafta 18 optimizasyonu)", "",
          "| | FIRMS | Open-Meteo | Yükseklik | Toplam istek |", "|---|---|---|---|---|",
          f"| Ay 1 (nokta başına istek) | 1 | 20 | 20 | **41** (≥ {cagri['ay1']['en_az_sure_sn']} sn) |",
          f"| Şimdi, ilk çalıştırma | {cagri['simdi_ilk']['firms']} | {cagri['simdi_ilk']['open_meteo']} | "
          f"{cagri['simdi_ilk']['yukseklik']} | **{cagri['simdi_ilk']['toplam']}** |",
          f"| Şimdi, tekrar (yükseklik önbellekte) | {cagri['simdi_tekrar']['firms']} | "
          f"{cagri['simdi_tekrar']['open_meteo']} | {cagri['simdi_tekrar']['yukseklik']} | "
          f"**{cagri['simdi_tekrar']['toplam']}** |", "",
          f"Not: {cagri['ay1']['not']}. Toplu istek: Open-Meteo 50 nokta/istek, Open-Topo-Data 20 nokta (100 konum)/istek. "
          "Ayrıca `/bolgeler` artık her çağrıda dış servise gitmiyor; 30 dakikada bir (BOLGE_TAZELIK_DK) hat çalışıyor, "
          "aradaki istekler DB'den okunuyor.", "",
          "## 3. DEM ölçümü (Ay 2 · Hafta 7)", "",
          "| Ölçüt | Değer |", "|---|---|"]
    etiket = {"dosya": "Dosya", "dosya_kb": "Dosya boyutu (KB, sıkıştırılmış)", "boyut_piksel": "Raster boyutu",
              "piksel_m": "Piksel boyu (m)", "zoom": "Karo zoom seviyesi", "kapsam": "Kapsam (bbox)",
              "alan_km2": "Yaklaşık alan (km²)", "bellek_mb": "Bellekte (MB)", "yukleme_ms": "Yükleme (ms)",
              "yukseklik_1000_nokta_ms": "1000 noktada yükseklik (ms)",
              "egim_turev_hazirlama_ms": "Eğim türevlerinin ilk hesabı (ms)",
              "egim_1000_nokta_ms": "1000 noktada eğim (ms)",
              "bes_nokta_200_merkez_ms": "200 merkez × 5 nokta (backend yolu, ms)",
              "karsilastirma_api": "Nokta API'siyle karşılaştırma"}
    for k, v in dem.items():
        s.append(f"| {etiket.get(k, k)} | {v} |")
    kb_km2 = dem["dosya_kb"] / dem["alan_km2"]
    s += ["", "**Sonuç:** pilot bölge için raster DEM, nokta API'sinden birkaç bin kat hızlı ve kota tüketmiyor. "
              "Pilot dışı noktalar için Open-Topo-Data (toplu) + kalıcı önbellek yeterli. İl ölçeğine çıkılırsa "
              f"il başına bir DEM kopyası önerilir (`data-processing/dem.py`): ölçülen yoğunluk {kb_km2:.1f} KB/km² → "
              f"Muğla ili (~12.650 km²) ≈ {kb_km2 * 12650 / 1024:.0f} MB sıkıştırılmış, bellekte ≈ "
              f"{dem['bellek_mb'] / dem['alan_km2'] * 12650:.0f} MB.", ""]
    (KLASOR / "PERFORMANS_RAPORU.md").write_text("\n".join(s), encoding="utf-8")
    (KLASOR / "veri").mkdir(exist_ok=True)
    (KLASOR / "veri" / "performans.json").write_text(json.dumps(
        {"endpointler": uc, "dinamik": dinamik, "dis_cagri": cagri, "dem": dem}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    print("\n".join(s))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tekrar", type=int, default=10)
    rapor_yaz(max(2, ap.parse_args().tekrar))
