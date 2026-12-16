"""AteşKes — Duman testi (smoke test) (Ay 5 · Hafta 19, Ay 6 · Hafta 22/24, Esma).

Çalışan bir sunucuya (yerel ya da canlı) karşı uçtan uca kontrol: veri çekme, API, DB,
model, rota, dinamik rota, CORS. Deploy sonrası ve sunumdan hemen önce çalıştırılır.

    python smoke_test.py                                   # http://127.0.0.1:8000
    python smoke_test.py --url https://ateskes-api.onrender.com --origin https://ateskes.vercel.app
    python smoke_test.py --yerel                           # sunucu açmadan, süreç içinde (TestClient)

Çıkış kodu: tüm kontroller geçerse 0, aksi halde 1.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

ROTA = dict(bas_lat=36.8616, bas_lon=28.2451, hedef_lat=36.8704, hedef_lon=28.2679)


class Istemci:
    def __init__(self, url: str | None):
        if url is None:
            import os
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from fastapi.testclient import TestClient

            import main
            self._c = TestClient(main.app)
            self._c.__enter__()
            self.taban = ""
        else:
            import requests
            self._c = requests.Session()
            self.taban = url.rstrip("/")

    def istek(self, yontem, yol, **kw):
        kw.setdefault("timeout", 120) if self.taban else None
        return self._c.request(yontem, self.taban + yol, **kw)


def kontroller(c: Istemci, origin: str | None):
    simdi = datetime.now(timezone.utc).isoformat()
    durum = {}

    def bolgeler(r):
        j = r.json()
        assert {"toplam_nokta", "veri", "meta"} <= set(j)
        durum["bolge"] = j["veri"][0]["bolge_id"] if j["veri"] else None
        return f"{j['toplam_nokta']} nokta, kaynak_durumu={j['meta']['kaynak_durumu']}"

    def izle(r):
        durum["rota_id"] = r.json()["id"]
        return f"id={durum['rota_id']}"

    yield "Sağlık", "GET", "/v1/saglik", {}, 200, lambda r: f"saglikli={r.json()['saglikli']}, eksik={len(r.json()['eksik_ayarlar'])}"
    yield "Sürüm", "GET", "/v1/surum", {}, 200, lambda r: f"api={r.json()['api_surumu']} model={r.json()['model_surumu']}"
    yield "Bölgeler (FIRMS+hava+eğim)", "GET", "/v1/bolgeler", {"params": {"limit": 5}}, 200, bolgeler
    yield "Bölgeler (Ay 1 yolu)", "GET", "/bolgeler", {"params": {"limit": 1}}, 200, None
    yield "Tek bölge", "GET", lambda: f"/v1/bolgeler/{durum.get('bolge') or 'yok'}", {}, \
        lambda: 200 if durum.get("bolge") else 404, None
    yield "İstatistikler", "GET", "/v1/istatistikler", {}, 200, None
    yield "Kaynak durumu", "GET", "/v1/saglik/kaynaklar", {}, 200, \
        lambda r: f"MAP_KEY tanımlı={r.json()['firms']['anahtar_tanimli']}"
    yield "Yollar (pilot)", "GET", "/v1/yollar", {"params": dict(min_lat=36.84, min_lon=28.22, max_lat=36.87,
                                                                  max_lon=28.26, limit=5)}, 200, \
        lambda r: f"{r.json()['toplam_yol']} yol, kaynak={r.json()['meta']['kaynak']}"
    yield "Yol ağı (graf)", "GET", "/v1/yol-agi", {"params": {"bicim": "graf", "limit": 5}}, 200, None
    yield "Kritik alanlar", "GET", "/v1/kritik-alanlar", {}, 200, lambda r: f"{r.json()['toplam']} alan"
    yield "Senaryolar", "GET", "/v1/senaryolar", {}, 200, lambda r: f"{len(r.json())} senaryo"
    yield "Senaryo GeoJSON", "GET", "/v1/senaryolar/yuksek_risk", {}, 200, \
        lambda r: f"{len(r.json()['features'])} özellik"
    yield "Rota (A*)", "GET", "/v1/rota", {"params": {**ROTA, "senaryo": "yuksek_risk"}}, 200, \
        lambda r: f"bulundu={r.json()['bulundu']}, {r.json()['meta']['hesaplama_ms']} ms"
    yield "Geçersiz rota → 400", "GET", "/v1/rota", {"params": {**ROTA, "bas_lat": 38.5}}, 400, None
    yield "Tahliye", "GET", "/v1/tahliye", {"params": {"senaryo": "yuksek_risk", "limit": 3}}, 200, \
        lambda r: str(r.json()["sayim"])
    yield "Müdahale", "GET", "/v1/mudahale", {"params": {"senaryo": "yuksek_risk"}}, 200, None
    yield "Tehdit ızgarası", "GET", "/v1/tehdit-izgarasi", {"params": {"senaryo": "yuksek_risk", "adim": 20}}, 200, None
    yield "Model kartı", "GET", "/v1/model-karti", {}, 200, None
    yield "Model: risk", "POST", "/v1/model/risk", {"json": {"lat": 37.03, "lon": 28.35, "zaman_damgasi": simdi,
                                                           "sicaklik": 35, "nem": 20, "ruzgar_hizi": 25}}, 200, \
        lambda r: f"yontem={r.json()['meta']['yontem']}"
    yield "Model: zaman damgası yok → 422", "POST", "/v1/model/risk", {"json": {"lat": 37.03, "lon": 28.35}}, 422, None
    yield "Model: yayılım", "POST", "/v1/model/yayilim", {"json": {
        "lat": 36.876, "lon": 28.232, "zaman_damgasi": simdi, "ruzgar_hizi": 35, "ruzgar_yonu": 315,
        "sicaklik": 38, "nem": 18}}, 200, lambda r: f"{r.json()['sonuc']['yayilma_hizi']}, baş yönü {r.json()['sonuc']['bas_yonu']}"
    yield "Rota izle: oluştur", "POST", "/v1/rota/izle", {"json": {**ROTA, "senaryo": "yuksek_risk"}}, 201, izle
    yield "Rota izle: koşul değişti", "GET", lambda: f"/v1/rota/izle/{durum.get('rota_id')}", \
        {"params": {"senaryo": "dinamik_ruzgar_donusu"}}, 200, lambda r: f"durum={r.json()['durum']}"
    yield "Rota izle: sil", "DELETE", lambda: f"/v1/rota/izle/{durum.get('rota_id')}", {}, 204, None
    yield "Metrikler", "GET", "/v1/metrikler", {}, 200, None
    if origin:
        yield "CORS (frontend kökeni)", "OPTIONS", "/v1/bolgeler", {"headers": {
            "Origin": origin, "Access-Control-Request-Method": "GET"}}, 200, \
            lambda r: (f"izin={r.headers.get('access-control-allow-origin')}"
                       if r.headers.get("access-control-allow-origin") in (origin, "*")
                       else (_ for _ in ()).throw(AssertionError("CORS izni yok")))


def calistir(url: str | None, origin: str | None) -> int:
    c = Istemci(url)
    hedef = url or "süreç içi (TestClient)"
    print(f"AteşKes smoke test → {hedef}\n")
    basarisiz = 0
    for ad, yontem, yol, kw, beklenen, kontrol in kontroller(c, origin):
        yol = yol() if callable(yol) else yol
        beklenen = beklenen() if callable(beklenen) else beklenen
        t0 = time.perf_counter()
        try:
            r = c.istek(yontem, yol, **kw)
            ms = (time.perf_counter() - t0) * 1000
            assert r.status_code == beklenen, f"HTTP {r.status_code} (beklenen {beklenen}): {r.text[:150]}"
            bilgi = kontrol(r) if kontrol else ""
            print(f"  OK    {ad:<34} {ms:8.0f} ms  {bilgi}")
        except Exception as e:
            basarisiz += 1
            print(f"  HATA  {ad:<34} {(time.perf_counter() - t0) * 1000:8.0f} ms  {type(e).__name__}: {e}")
    print(f"\n{'TÜMÜ GEÇTİ' if not basarisiz else f'{basarisiz} KONTROL BAŞARISIZ'}")
    return 1 if basarisiz else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--yerel", action="store_true", help="sunucu olmadan süreç içinde çalıştır")
    ap.add_argument("--origin", default=None, help="CORS kontrolü için frontend adresi")
    a = ap.parse_args()
    sys.exit(calistir(None if a.yerel else a.url, a.origin))
