"""Veri hattı, /bolgeler, yedek davranışı, veritabanı göçü (Ay 2 · Hafta 6-8, Ay 5 · Hafta 19)."""
import sqlite3

from conftest import SahteYanit


def test_pipeline_uctan_uca(sahte, temiz_db):
    import pipeline
    from veritabani import son_kaynak_kayitlari, tum_bolgeleri_getir, veritabani_baglan
    rapor = pipeline.calistir(limit=10)
    assert rapor["durum"] == "basarili"  # Overpass yok ama kritik alanlar pilot kopyadan geldi
    conn = veritabani_baglan()
    satirlar = {b["bolge_id"]: b for b in tum_bolgeleri_getir(conn)}
    adimlar = son_kaynak_kayitlari(conn)
    conn.close()
    assert len(satirlar) == 3
    pilot = satirlar["nokta_36.876_28.232"]
    assert pilot["egim_derece"] is not None and pilot["sicaklik"] == 37.5
    assert 0 <= pilot["risk_skoru"] <= 1 and pilot["yayilma_hizi"] in ("yavas", "orta", "hizli")
    assert pilot["tespit_zamani"] == "2026-08-14T11:30:00Z" and pilot["guven"] == "yuksek"
    assert pilot["kaynak_hatasi"] is None and pilot["veri_surumu"].startswith("vs-")
    # Toplu istekler: 3 nokta → 1 hava isteği, pilot dışı 2 nokta → 1 yükseklik isteği
    assert sahte.sayi("open-meteo") == 1 and sahte.sayi("opentopodata") == 1
    assert {a["kaynak"] for a in adimlar} >= {"firms", "yukseklik", "open_meteo", "kritik_alanlar", "hesaplama"}


def test_pipeline_firms_yoksa_db_korunur(sahte, temiz_db):
    import pipeline
    from veritabani import tum_bolgeleri_getir, veritabani_baglan
    pipeline.calistir()
    sahte.senaryo["firms"] = SahteYanit(503, "bakımda")
    rapor = pipeline.calistir()
    assert rapor["durum"] == "basarisiz" and "FIRMS" in rapor["mesaj"]
    conn = veritabani_baglan()
    assert len(tum_bolgeleri_getir(conn)) == 3
    conn.close()


def test_pipeline_hava_yoksa_null_ve_kaynak_hatasi(sahte, temiz_db):
    import pipeline
    from veritabani import tum_bolgeleri_getir, veritabani_baglan
    sahte.senaryo["open-meteo"] = SahteYanit(503, "yok")
    pipeline.calistir()
    conn = veritabani_baglan()
    b = tum_bolgeleri_getir(conn)[0]
    conn.close()
    assert b["sicaklik"] is None and b["risk_skoru"] is None
    assert "open_meteo" in b["kaynak_hatasi"], "sahte değer üretilmemeli (VERI_STANDARDI §4)"


def test_pipeline_ikinci_calistirmada_yukseklik_tekrar_cekilmez(sahte, temiz_db):
    import pipeline
    pipeline.calistir()
    pipeline.calistir()
    assert sahte.sayi("opentopodata") == 1


def test_bolgeler_yenilenir_sonra_taze(istemci, sahte):
    r = istemci.get("/bolgeler")
    j = r.json()
    assert r.status_code == 200 and j["meta"]["kaynak_durumu"] == "yenilendi" and j["toplam_nokta"] == 3
    firms_once = sahte.sayi("firms")
    j2 = istemci.get("/v1/bolgeler").json()
    assert j2["meta"]["kaynak_durumu"] == "taze" and sahte.sayi("firms") == firms_once
    # Ay 1 sözleşmesindeki alanlar duruyor
    for alan in ("bolge_id", "lat", "lon", "risk_skoru", "oncelik_skoru", "tahliye_skoru", "yangin_yonu_derece",
                 "yayilma_hizi", "yukseklik_metre", "egim_derece", "guncelleme_zamani", "acq_date", "confidence"):
        assert alan in j2["veri"][0]


def test_bolgeler_risk_filtresi_ve_limit(istemci):
    j = istemci.get("/bolgeler", params={"min_risk": 0.99}).json()
    assert all(b["risk_skoru"] >= 0.99 for b in j["veri"])
    assert istemci.get("/bolgeler", params={"limit": 1}).json()["toplam_nokta"] == 1
    r = istemci.get("/bolgeler", params={"min_risk": 0.8, "max_risk": 0.2})
    assert r.status_code == 400 and r.json()["hata"]["kod"] == "GECERSIZ_ARALIK"


def test_firms_kapaliyken_bos_db_ornek_veri(istemci, sahte):
    sahte.senaryo["firms"] = SahteYanit(503, "kapalı")
    j = istemci.get("/bolgeler").json()
    assert j["meta"]["kaynak_durumu"] == "ornek_veri" and j["toplam_nokta"] > 0
    assert all(b["kaynak"].startswith("ORNEK_VERI") for b in j["veri"])
    assert "ORNEK_VERI" in j["meta"]["uyari"]


def test_firms_kapaliyken_son_bilinen_veri(istemci, sahte):
    istemci.get("/bolgeler")
    sahte.senaryo["firms"] = SahteYanit(503, "kapalı")
    j = istemci.get("/bolgeler", params={"yenile": True}).json()
    assert j["meta"]["kaynak_durumu"] == "onbellek" and j["toplam_nokta"] == 3


def test_firms_sifir_yangin_eski_noktalari_gostermez(istemci, sahte):
    istemci.get("/bolgeler")
    sahte.senaryo["firms"] = SahteYanit(200, "latitude,longitude,acq_date,acq_time,confidence\n")
    j = istemci.get("/bolgeler", params={"yenile": True}).json()
    assert j["toplam_nokta"] == 0 and j["meta"]["kaynak_durumu"] == "bos"


def test_tek_bolge_ve_404(istemci):
    istemci.get("/bolgeler")
    assert istemci.get("/bolgeler/nokta_36.876_28.232").json()["lat"] == 36.876
    r = istemci.get("/v1/bolgeler/yok")
    assert r.status_code == 404 and r.json()["hata"]["kod"] == "BOLGE_YOK" and r.json()["istek_id"]


def test_istatistikler(istemci):
    istemci.get("/bolgeler")
    j = istemci.get("/istatistikler").json()
    assert j["toplam_bolge"] == 3 and len(j["en_yuksek_riskli_3"]) == 3


def test_eski_veritabani_goc_edilir(tmp_path):
    """Ay 1 şemasıyla oluşturulmuş veriler.db açılınca yeni sütunlar eklenir, veri kaybolmaz."""
    import veritabani
    yol = str(tmp_path / "eski.db")
    c = sqlite3.connect(yol)
    c.execute("CREATE TABLE bolgeler (bolge_id TEXT PRIMARY KEY, lat REAL, lon REAL, risk_skoru REAL, "
              "oncelik_skoru REAL, tahliye_skoru REAL, guncelleme_zamani TEXT)")
    c.execute("INSERT INTO bolgeler VALUES ('eski_01', 37.2, 28.3, 0.75, 0.68, 0.55, '2026-08-14T12:00:00')")
    c.commit()
    c.close()
    conn = veritabani.veritabani_baglan(yol)
    b = veritabani.bolge_getir(conn, "eski_01")
    conn.close()
    assert b["risk_skoru"] == 0.75 and b["egim_derece"] is None and "kaynak_hatasi" in b
    assert veritabani.iso_oku(b["guncelleme_zamani"]).tzinfo is not None
