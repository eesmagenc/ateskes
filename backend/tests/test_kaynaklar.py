"""Dış servis istemcisi ve kaynak modülleri (Ay 2 · Hafta 5-7)."""
import pytest

import http_istemci
from conftest import FIRMS_CSV, SahteYanit
from http_istemci import KaynakHatasi
from kaynaklar import firms, meteo, yukseklik


# ---------------------------------------------------------------- http_istemci
def test_retry_sonra_basari(sahte):
    sahte.senaryo["open-meteo"] = [SahteYanit(503, "meşgul"), SahteYanit(200, {"current": {}})]
    r = http_istemci.istek("open_meteo", "GET", "https://api.open-meteo.com/v1/forecast")
    assert r.status_code == 200
    ist = http_istemci.istatistikler()["open_meteo"]
    assert ist["yeniden_deneme"] == 1 and ist["basarili"] == 1


def test_4xx_tekrar_denenmez(sahte):
    sahte.senaryo["firms"] = SahteYanit(400, "Invalid MAP_KEY GIZLI-TEST-ANAHTARI-123")
    with pytest.raises(KaynakHatasi) as e:
        http_istemci.istek("firms", "GET", "https://firms.modaps.eosdis.nasa.gov/x")
    assert sahte.sayi("firms") == 1
    assert "GIZLI-TEST-ANAHTARI-123" not in str(e.value), "MAP_KEY hata mesajına sızmamalı"


def test_zaman_asimi_kaynak_hatasina_doner(sahte):
    import requests
    sahte.senaryo["open-meteo"] = requests.exceptions.Timeout("yavaş")
    with pytest.raises(KaynakHatasi) as e:
        http_istemci.istek("open_meteo", "GET", "https://api.open-meteo.com/v1/forecast")
    assert "zaman aşımı" in e.value.mesaj
    assert sahte.sayi("open-meteo") == 3  # HTTP_DENEME=3


# ---------------------------------------------------------------- FIRMS
def test_firms_csv_standart_kayit():
    kayitlar = firms.csv_coz(FIRMS_CSV, "VIIRS_SNPP_NRT")
    assert len(kayitlar) == 3
    k = kayitlar[0]
    assert k["lat"] == 36.876 and k["lon"] == 28.232
    assert k["tespit_zamani"] == "2026-08-14T11:30:00Z"
    assert k["guven"] == "yuksek" and k["confidence"] == "h"
    assert k["frp"] == 25.4 and k["acq_date"] == "2026-08-14"


@pytest.mark.parametrize("ham,beklenen", [("h", "yuksek"), ("n", "nominal"), ("l", "dusuk"), ("95", "yuksek"),
                                          ("50", "nominal"), ("10", "dusuk"), ("", "bilinmiyor"), ("x", "bilinmiyor")])
def test_guven_normalize(ham, beklenen):
    assert firms.guven_normalize(ham) == beklenen


def test_firms_tek_haneli_saat():
    assert firms.tespit_zamani("2026-08-14", "4") == "2026-08-14T00:04:00Z"


def test_firms_gecersiz_anahtar_metni(sahte):
    sahte.senaryo["firms"] = SahteYanit(200, "Invalid MAP_KEY.")
    with pytest.raises(KaynakHatasi):
        firms.aktif_yanginlar()


def test_firms_bozuk_satir_atlanir():
    csv = FIRMS_CSV + "bozuk,satir\n,,,\n"
    assert len(firms.csv_coz(csv, "VIIRS_SNPP_NRT")) == 3


def test_firms_en_yeni_once(sahte):
    k = firms.aktif_yanginlar()
    assert [x["tespit_zamani"] for x in k] == sorted([x["tespit_zamani"] for x in k], reverse=True)


# ---------------------------------------------------------------- Open-Meteo
def test_meteo_toplu_tek_istek(sahte):
    noktalar = [(37.0 + i / 100, 28.0) for i in range(7)]
    sonuc = meteo.hava_toplu(noktalar)
    assert len(sonuc) == 7 and all(s["ruzgar_hizi"] == 32.0 for s in sonuc)
    assert sahte.sayi("open-meteo") == 1, "7 nokta tek istekte çekilmeli"
    assert sonuc[0]["olcum_zamani"] == "2026-08-14T11:30:00Z"


def test_meteo_servis_yoksa_hata(sahte):
    sahte.senaryo["open-meteo"] = SahteYanit(503, "yok")
    with pytest.raises(KaynakHatasi):
        meteo.hava_toplu([(37.0, 28.0)])
    assert meteo.hava_verisi_cek(37.0, 28.0) is None


# ---------------------------------------------------------------- Yükseklik
def test_pilot_bolgede_aga_cikilmaz(sahte, temiz_db):
    from veritabani import veritabani_baglan
    conn = veritabani_baglan()
    y = yukseklik.yukseklikler_toplu([(36.85, 28.25)], conn)
    conn.close()
    assert y[(36.85, 28.25)]["kaynak"] == "pilot_dem"
    assert sahte.sayi("opentopodata") == 0


def test_toplu_yukseklik_ve_onbellek(sahte, temiz_db):
    from veritabani import veritabani_baglan
    conn = veritabani_baglan()
    noktalar = [(38.0 + i / 100, 30.0) for i in range(25)]  # 25 nokta × 5 = 125 konum → 2 istek
    y = yukseklik.yukseklikler_toplu(noktalar, conn)
    assert len(y) == 25 and sahte.sayi("opentopodata") == 2
    y2 = yukseklik.yukseklikler_toplu(noktalar, conn)
    conn.close()
    assert sahte.sayi("opentopodata") == 2, "ikinci çağrı önbellekten gelmeli"
    assert y2[noktalar[0]]["merkez"] == 300.0


def test_birincil_kaynak_yoksa_yedege_duser(sahte, temiz_db):
    sahte.senaryo["opentopodata"] = SahteYanit(503, "kapalı")
    sahte.senaryo["open-elevation"] = lambda json=None, **k: SahteYanit(
        200, {"results": [{"elevation": 100.0 + i} for i in range(len(json["locations"]))]})
    y = yukseklik.yukseklikler_toplu([(39.0, 33.0)], None)
    assert y[(39.0, 33.0)]["kaynak"] == "open_elevation"


def test_hicbir_kaynak_yoksa_bos(sahte):
    sahte.senaryo["opentopodata"] = SahteYanit(503, "kapalı")
    assert yukseklik.yukseklikler_toplu([(39.0, 33.0)], None) == {}
    assert yukseklik.yukseklik_cek(39.0, 33.0) is None


def test_firms_iki_uydu_tekrarlari_birlestirir(sahte):
    # Sahte oturum her iki ürün (NOAA-21, NOAA-20) için aynı 3 tespiti döndürür → 3 tekil yangın
    k = firms.aktif_yanginlar()
    assert sahte.sayi("firms") == 2 and len(k) == 3 and all(x["tespit_sayisi"] == 2 for x in k)


def test_firms_bir_urun_duserse_digeriyle_devam(sahte):
    sahte.senaryo["NOAA21"] = SahteYanit(503, "kapalı")
    sahte.senaryo = {"NOAA21": sahte.senaryo.pop("NOAA21"), **sahte.senaryo}  # önce eşleşsin
    assert len(firms.aktif_yanginlar()) == 3


def test_tekillestir_400m():
    a = {"lat": 37.0, "lon": 28.0, "frp": 2.0, "tespit_zamani": "2026-08-14T11:00:00Z"}
    b = {"lat": 37.002, "lon": 28.002, "frp": 9.0, "tespit_zamani": "2026-08-14T10:00:00Z"}
    c = {"lat": 37.02, "lon": 28.0, "frp": 1.0, "tespit_zamani": "2026-08-14T09:00:00Z"}
    t = firms.tekillestir([a, b, c])
    assert len(t) == 2 and t[0]["frp"] == 9.0 and t[0]["tespit_zamani"] == a["tespit_zamani"]
