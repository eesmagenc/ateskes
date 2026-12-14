"""Gerçek Marmaris pilot verisiyle senaryo testleri (Hafta 19: beklenen davranışlar).
İnternet gerektirmez; ~30 sn sürer."""
import pytest

from hesaplamalar import ruzgar_egime_uyumlu_mu, yayilma_hizi_belirle
from senaryolar import duyarlilik_analizi, pilot, senaryo_calistir


@pytest.fixture(scope="module")
def p():
    return pilot()


def test_pilot_veri_yuklenir(p):
    assert p.G.number_of_nodes() > 10_000
    assert len(p.itfaiyeler) >= 1
    assert any(n["tip"] == "hastane" for n in p.noktalar)


def test_dusuk_risk(p):
    s = senaryo_calistir("dusuk_risk", kaydet=False)
    assert s["tahliye_sayim"]["ACIL"] == 0
    assert s["mudahale"]["bulundu"]


def test_yuksek_risk(p):
    s = senaryo_calistir("yuksek_risk", kaydet=False)
    assert s["tahliye_sayim"]["ACIL"] >= 1
    tipler = {k["tip"] for k in s["tahliye_listesi"] if k["durum"] in ("ACIL", "HAZIRLIK")}
    assert {"hastane", "okul", "otel"} <= tipler
    y = s["yanginlar"][0]
    assert 100 <= y["bas_yonu"] <= 170  # KB rüzgarı → GD'ya yayılım
    m = s["mudahale"]
    assert m["bulundu"] and m["rota"]["maks_egim_yuzde"] <= 32
    # İtfaiye baş yönünden yaklaşmaz
    from hesaplamalar import aci_farki
    assert aci_farki(m["yaklasma_yonu_derece"], y["bas_yonu"]) >= 90


def test_hizli_yayilim_dik(p):
    s = senaryo_calistir("hizli_yayilim_dik", kaydet=False)
    y = s["yanginlar"][0]
    assert ruzgar_egime_uyumlu_mu(y["ruzgar_yonu"], y["yukari_yon"])
    assert yayilma_hizi_belirle(y["ruzgar_hizi"], y["egim_derece"], True) == "hizli"
    k = s["karsilastirma"]
    assert k["en_kisa"]["maks_egim_yuzde"] > 25          # en kısa rota dik
    assert k["onerilen"]["maks_egim_yuzde"] <= 32        # önerilen rota kapatma sınırını aşmıyor
    assert k["onerilen"]["dik_yol_m"] < k["en_kisa"]["dik_yol_m"]


def test_dinamik(p):
    s = senaryo_calistir("dinamik_ruzgar_donusu", kaydet=False)
    assert s["sonra"]["eski_mudahale_rotasi"]["durum"] in ("gecerli", "degisti", "kesildi")
    assert s["sonra"]["durumu_degisen_alanlar"]
    assert s["yeniden_hesap_suresi_sn"] < 30


def test_duyarlilik_tehdit_agirligi_artinca_maruziyet_azalir(p):
    d = {r["deneme"]: r for r in duyarlilik_analizi()}
    assert d["w_tehdit=12.0"]["tehditli_m"] <= d["w_tehdit=0.0"]["tehditli_m"]
    assert d["tehdit_esigi=0.4"]["maks_tehdit"] <= 0.4 + 1e-9
