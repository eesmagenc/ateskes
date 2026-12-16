"""Model, rota, yol ağı, dinamik rota ve sistem endpoint'leri (Ay 3-6)."""
from datetime import datetime, timedelta, timezone

import pytest

SIMDI = lambda: datetime.now(timezone.utc).isoformat()  # noqa: E731
ROTA = dict(bas_lat=36.8616, bas_lon=28.2451, hedef_lat=36.8704, hedef_lon=28.2679)


# ---------------------------------------------------------------- sistem / güvenlik
def test_saglik_ve_surum(istemci):
    j = istemci.get("/saglik").json()
    assert j["durum"] == "API çalışıyor" and j["kontroller"]["veritabani"] == "ok"
    s = istemci.get("/v1/surum").json()
    assert s["api_surumu"] == "1.0.0" and s["model_surumu"] == "risk_model_v1"


def test_debug_firms_kaldirildi_ve_anahtar_sizmaz(istemci):
    assert istemci.get("/debug-firms").status_code == 404
    for yol in ("/saglik", "/v1/saglik/kaynaklar", "/v1/metrikler", "/bolgeler", "/v1/pipeline/son", "/openapi.json"):
        assert "GIZLI-TEST-ANAHTARI-123" not in istemci.get(yol).text, yol


def test_istek_kimligi_ve_sure_basligi(istemci):
    r = istemci.get("/", headers={"X-Istek-Id": "abc123"})
    assert r.headers["X-Istek-Id"] == "abc123" and float(r.headers["X-Isleme-Suresi-Ms"]) >= 0


def test_v1_ve_eski_yollar_ayni(istemci):
    assert istemci.get("/v1/senaryolar").json() == istemci.get("/senaryolar").json()
    yollar = istemci.get("/openapi.json").json()["paths"]
    assert all(p.startswith("/v1") for p in yollar), "dokümanda yalnızca /v1 sözleşmesi görünmeli"


def test_metrikler_endpoint_sablonu(istemci):
    istemci.get("/v1/senaryolar")
    m = istemci.get("/v1/metrikler").json()["endpointler"]
    assert "GET /v1/senaryolar" in m and m["GET /v1/senaryolar"]["istek"] >= 1


def test_pipeline_elle_calistirma(istemci):
    r = istemci.post("/v1/pipeline/calistir", params={"limit": 2})
    assert r.status_code == 200 and r.json()["islenen"] == 2
    assert istemci.get("/v1/pipeline/son").json()["calistirma_id"] == r.json()["calistirma_id"]


# ---------------------------------------------------------------- model (Ay 3)
def test_risk_zaman_damgasi_zorunlu(istemci):
    r = istemci.post("/v1/model/risk", json={"lat": 37.03, "lon": 28.35})
    assert r.status_code == 422 and r.json()["hata"]["detay"][0]["alan"] == "zaman_damgasi"


def test_risk_saat_dilimsiz_zaman_reddedilir(istemci):
    r = istemci.post("/v1/model/risk", json={"lat": 37.03, "lon": 28.35, "zaman_damgasi": "2026-08-14T12:00:00"})
    assert r.status_code == 422


def test_risk_kapsam_disi_gun(istemci):
    gecmis = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    r = istemci.post("/v1/model/risk", json={"lat": 37.03, "lon": 28.35, "zaman_damgasi": gecmis})
    assert r.status_code == 422 and r.json()["hata"]["kod"] == "MODEL_ZAMAN_KAPSAMI_DISI"


@pytest.mark.parametrize("govde", [{"lat": 95, "lon": 28}, {"lat": 37, "lon": 28, "nem": 140},
                                   {"lat": "abc", "lon": 28}])
def test_risk_bozuk_girdi(istemci, govde):
    r = istemci.post("/v1/model/risk", json={**govde, "zaman_damgasi": SIMDI()})
    assert r.status_code == 422 and r.json()["hata"]["kod"] == "GECERSIZ_GIRDI"


def test_risk_sonuc_meta_ve_kayit(istemci):
    r = istemci.post("/v1/model/risk", json={"lat": 37.03, "lon": 28.35, "zaman_damgasi": SIMDI(),
                                            "sicaklik": 36, "nem": 20, "ruzgar_hizi": 30, "egim_derece": 12})
    j = r.json()
    assert r.status_code == 200 and j["sonuc"]["yontem"] in ("model_v1", "kural_v2")
    assert j["meta"]["model_surumu"] == "risk_model_v1" and j["meta"]["kayit_id"]
    g = istemci.get("/v1/model/gecmis", params={"tur": "risk"}).json()
    assert g["toplam"] == 1 and g["veri"][0]["id"] == j["meta"]["kayit_id"]


def test_risk_girdi_yoksa_anlamli_hata(istemci):
    # Canlı hava yok (testte ağ kapalı) ve parametre verilmemiş
    r = istemci.post("/v1/model/risk", json={"lat": 37.03, "lon": 28.35, "zaman_damgasi": SIMDI()})
    assert r.status_code == 422 and r.json()["hata"]["kod"] == "EKSIK_GIRDI"


def test_yayilim(istemci):
    r = istemci.post("/v1/model/yayilim", json={"lat": 36.876, "lon": 28.232, "zaman_damgasi": SIMDI(),
                                               "ruzgar_hizi": 35, "ruzgar_yonu": 315, "sicaklik": 38, "nem": 18})
    s = r.json()["sonuc"]
    assert r.status_code == 200
    assert 90 <= s["bas_yonu_derece"] <= 180, "KB rüzgarı → yangın GD'ya ilerlemeli"
    assert s["belirsizlik"]["bas_alt_m_sa"] < s["bas_yayilma_m_sa"] < s["belirsizlik"]["bas_ust_m_sa"]
    assert s["egim_kaynagi"] == "pilot_dem" and len(s["tahmini_cevre"]["features"]) == 4


def test_yayilim_ufuk_dogrulama(istemci):
    r = istemci.post("/v1/model/yayilim", json={"lat": 36.876, "lon": 28.232, "zaman_damgasi": SIMDI(),
                                               "ruzgar_hizi": 35, "ruzgar_yonu": 315, "sicaklik": 38, "nem": 18,
                                               "ufuk_saat": [48]})
    assert r.status_code == 422


# ---------------------------------------------------------------- rota (Ay 4)
def test_rota_gecersiz_girdiler(istemci):
    assert istemci.get("/v1/rota", params={**ROTA, "bas_lat": 38.5, "senaryo": "yuksek_risk"}).json()["hata"][
        "kod"] == "PILOT_BOLGE_DISI"
    r = istemci.get("/v1/rota", params={**ROTA, "hedef_lat": ROTA["bas_lat"], "hedef_lon": ROTA["bas_lon"],
                                         "senaryo": "yuksek_risk"})
    assert r.status_code == 400 and r.json()["hata"]["kod"] == "BASLANGIC_HEDEF_AYNI"
    assert istemci.get("/v1/rota", params={**ROTA, "profil": "tank"}).json()["hata"]["kod"] == "GECERSIZ_PROFIL"
    assert istemci.get("/v1/rota", params={**ROTA, "bas_lat": 200}).status_code == 422
    assert istemci.get("/v1/rota", params={**ROTA, "senaryo": "yok"}).json()["hata"]["kod"] == "SENARYO_YOK"


def test_rota_ve_tahliye_ayni_tehdit_surumu(istemci):
    r = istemci.get("/v1/rota", params={**ROTA, "senaryo": "yuksek_risk"}).json()
    t = istemci.get("/v1/tahliye", params={"senaryo": "yuksek_risk", "limit": 3}).json()
    assert r["bulundu"] and r["meta"]["tehdit_surumu"] == t["meta"]["tehdit_surumu"] == "senaryo:yuksek_risk"
    assert r["meta"]["veri_surumu"] == t["meta"]["veri_surumu"]
    assert r["meta"]["rota_hesap_ms"] > 0


def test_canli_veride_aktif_yangin_yoksa_404(istemci):
    r = istemci.get("/v1/tahliye")
    assert r.status_code == 404 and r.json()["hata"]["kod"] == "AKTIF_YANGIN_YOK"


def test_canli_tehdit_surumu_pipeline_ile_degisir(istemci):
    istemci.get("/bolgeler")  # pilot içinde 1 yangın yazılır
    t1 = istemci.get("/v1/tahliye", params={"limit": 1}).json()["meta"]["tehdit_surumu"]
    t2 = istemci.get("/v1/tahliye", params={"limit": 1}).json()["meta"]["tehdit_surumu"]
    assert t1 == t2 and t1.startswith("canli:")
    import time
    time.sleep(0.01)  # tarama zamanları milisaniye çözünürlüklü
    istemci.post("/v1/pipeline/calistir")
    t3 = istemci.get("/v1/tahliye", params={"limit": 1}).json()["meta"]["tehdit_surumu"]
    assert t3 != t1


def test_dinamik_senaryo_rota_endpointlerinde(istemci):
    j = istemci.get("/v1/tahliye", params={"senaryo": "dinamik_ruzgar_donusu"}).json()
    assert j["sayim"]["ACIL"] >= 1


# ---------------------------------------------------------------- yol ağı (Ay 4 · H13)
def test_yol_agi_geojson_ve_graf(istemci):
    g = istemci.get("/v1/yol-agi", params={"limit": 50}).json()
    assert g["type"] == "FeatureCollection" and g["ozet"]["graf"]["dugum"] > 20000
    p = g["features"][0]["properties"]
    assert {"yol_tipi", "erisilebilirlik", "hiz_kmsa", "egim_maks_yuzde", "profil_icin_kapali_kesim"} <= set(p)
    graf = istemci.get("/v1/yol-agi", params={"bicim": "graf", "limit": 10}).json()
    assert len(graf["kenarlar"]) == 10 and len(graf["kenarlar"][0]) == len(graf["kenar_alanlari"])


def test_yol_agi_profil_farki(istemci):
    i = istemci.get("/v1/yol-agi", params={"profil": "itfaiye", "yol_tipi": "orman_yolu", "limit": 5}).json()
    t = istemci.get("/v1/yol-agi", params={"profil": "tahliye", "yol_tipi": "orman_yolu", "limit": 5}).json()
    assert i["features"][0]["properties"]["erisilebilirlik"] != t["features"][0]["properties"]["erisilebilirlik"]


def test_yollar_pilot_ve_overpass_yedegi(istemci):
    bbox = {"min_lat": 36.84, "min_lon": 28.22, "max_lat": 36.87, "max_lon": 28.26}
    j = istemci.get("/v1/yollar", params={**bbox, "limit": 5}).json()
    assert j["meta"]["kaynak"] == "pilot_kopya" and j["toplam_yol"] == 5
    assert all(y["tip"] in ("ana_yol", "tali_yol", "servis", "orman_yolu") for y in j["veri"])
    # canlı istenip Overpass 429 verirse → pilot kopya + uyarı
    j = istemci.get("/v1/yollar", params={**bbox, "kaynak": "canli", "limit": 5}).json()
    assert j["meta"]["kaynak"] == "pilot_kopya" and j["meta"]["uyari"]
    # pilot dışı + Overpass yok → 503
    r = istemci.get("/v1/yollar", params={"min_lat": 39.9, "min_lon": 32.8, "max_lat": 40.0, "max_lon": 32.9})
    assert r.status_code == 503
    assert istemci.get("/v1/yollar", params={**bbox, "max_lat": 30}).json()["hata"]["kod"] == "GECERSIZ_BBOX"


def test_kritik_alanlar_onbellek(istemci):
    j1 = istemci.get("/v1/kritik-alanlar").json()
    assert j1["toplam"] > 100 and j1["meta"]["guncelleme"]["kaynak"] == "pilot_kopya"
    assert j1["meta"]["guncelleme"]["arka_planda_yenileniyor"] is True
    j2 = istemci.get("/v1/kritik-alanlar", params={"tip": "hastane"}).json()
    assert j2["meta"]["guncelleme"]["onbellek"] is True and set(j2["sayim"]) == {"hastane"}


# ---------------------------------------------------------------- dinamik rota (Ay 4 · H16)
def test_rota_izleme_akisi(istemci):
    m = istemci.get("/v1/mudahale", params={"senaryo": "yuksek_risk"}).json()
    bas, hedef = m["rota"]["geometry"]["coordinates"][0], m["rota"]["geometry"]["coordinates"][-1]
    r = istemci.post("/v1/rota/izle", json={"bas_lat": bas[1], "bas_lon": bas[0], "hedef_lat": hedef[1],
                                            "hedef_lon": hedef[0], "profil": "itfaiye", "senaryo": "yuksek_risk"})
    assert r.status_code == 201
    rid = r.json()["id"]
    ayni = istemci.get(f"/v1/rota/izle/{rid}").json()
    assert ayni["yeniden_hesaplandi"] is False and ayni["durum"] == "aktif"
    sonra = istemci.get(f"/v1/rota/izle/{rid}", params={"senaryo": "dinamik_ruzgar_donusu"}).json()
    assert sonra["yeniden_hesaplandi"] and sonra["durum"] in ("degisti", "kesildi", "gecerli")
    assert sonra["tehdit_surumu"] == "senaryo:dinamik_ruzgar_donusu" and sonra["neden"]
    # Aynı tehdit durumuyla tekrar sorulursa yeniden hesap yapılmaz
    assert istemci.get(f"/v1/rota/izle/{rid}").json()["yeniden_hesaplandi"] is False
    assert istemci.delete(f"/v1/rota/izle/{rid}").status_code == 204
    assert istemci.get(f"/v1/rota/izle/{rid}").status_code == 404
