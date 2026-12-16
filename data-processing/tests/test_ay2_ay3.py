"""Ay 2-3 modülleri: FWI, arazi örtüsü, veri kalitesi, eğim karşılaştırması, model metrikleri, risk servisi yedeği."""
import math

import numpy as np
import pandas as pd
import pytest

import fwi
from arazi_ortusu import AraziOrtusu
from veri_kalitesi import aralik_disi, eksik_degerler, geometri_kontrol, kontrol_et, tekrarlar


# --- FWI -------------------------------------------------------------------
def test_fwi_standart_test_vektoru():
    """Van Wagner & Pickett (1985) test dizisinin 1. günü: T=17, RH=42, W=25, P=0, Nisan."""
    g = fwi.fwi_gun(fwi.BASLANGIC, 17, 42, 25, 0, 4)
    assert g.ffmc == pytest.approx(87.7, abs=0.1)
    assert g.dmc == pytest.approx(8.5, abs=0.1)
    assert g.dc == pytest.approx(19.0, abs=0.1)
    assert g.isi == pytest.approx(10.9, abs=0.1)
    assert g.bui == pytest.approx(8.5, abs=0.1)
    assert g.fwi == pytest.approx(10.1, abs=0.1)


def test_fwi_yagis_kurulugu_dusurur():
    kuru = fwi.fwi_gun({"ffmc": 92, "dmc": 60, "dc": 400}, 32, 20, 20, 0, 8)
    yagisli = fwi.fwi_gun({"ffmc": 92, "dmc": 60, "dc": 400}, 32, 20, 20, 25, 8)
    assert yagisli.ffmc < kuru.ffmc and yagisli.dmc < kuru.dmc and yagisli.dc < kuru.dc
    assert yagisli.fwi < kuru.fwi


def test_fwi_risk_skoru_monoton_ve_sinirli():
    x = [fwi.fwi_risk_skoru(f) for f in range(0, 100, 2)]
    assert all(a <= b for a, b in zip(x, x[1:]))
    assert x[0] == 0 and x[-1] == 1.0


def test_effis_siniflari():
    assert fwi.effis_sinifi(3) != fwi.effis_sinifi(60)


# --- Arazi örtüsü ------------------------------------------------------------
def _sentetik_arazi():
    s = np.full((100, 100), 10, dtype=np.uint8)   # hepsi ağaç
    s[:, 50:] = 80                                 # doğu yarısı su
    return AraziOrtusu(s, 36.0, 28.0, 36.1, 28.1)


def test_arazi_sinif_ve_yakit():
    a = _sentetik_arazi()
    assert a.sinif_al(36.05, 28.02) == "agac"
    assert a.yakit_al(36.05, 28.02) == 1.0
    assert a.sinif_al(36.05, 28.08) == "su"
    assert a.yakit_al(36.05, 28.08) == 0.0


def test_arazi_yakit_orani_sinirda_yarim():
    a = _sentetik_arazi()
    orta = a.yakit_orani(36.05, 28.05, yaricap_m=500)
    assert 0.3 < orta < 0.7
    assert a.yakit_orani(36.05, 28.01, yaricap_m=300) == pytest.approx(1.0, abs=0.01)


def test_arazi_sinif_oranlari_toplami_bir(tmp_path):
    a = _sentetik_arazi()
    o = a.sinif_oranlari(36.0, 28.0, 36.1, 28.1)
    assert sum(o.values()) == pytest.approx(1.0)
    assert o["agac"] == pytest.approx(0.5, abs=0.02)
    yol = tmp_path / "a.npz"
    a.kaydet(str(yol))
    b = AraziOrtusu.yukle(str(yol))
    assert b.sinif_al(36.05, 28.02) == "agac"


# --- Veri kalitesi -----------------------------------------------------------
def test_kalite_aralik_eksik_tekrar():
    df = pd.DataFrame({"bolge_id": ["a", "a", "b"], "lat": [36.8, 36.8, 36.9], "lon": [28.2, 28.2, 28.3],
                       "nem": [40, 140, None], "sicaklik": [30, 25, 20]})
    assert any(b.sutun == "nem" for b in aralik_disi(df))
    assert any(b.sutun == "nem" for b in eksik_degerler(df))
    assert tekrarlar(df, ["bolge_id"])[0].adet == 1


def test_kalite_lat_lon_yer_degistirme():
    df = pd.DataFrame({"lat": [28.2], "lon": [36.8]})
    assert any("yer değiştirmiş" in b.aciklama for b in geometri_kontrol(df))


def test_kalite_temiz_veri_hatasiz():
    df = pd.DataFrame({"hucre_id": ["h1", "h2"], "lat": [36.8, 36.9], "lon": [28.2, 28.3],
                       "nem_min": [30, 40], "fwi": [12.0, 30.0]})
    assert not [b for b in kontrol_et(df, ["hucre_id"]) if b.seviye == "hata"]


# --- Eğim karşılaştırması -------------------------------------------------------
def test_yeni_egim_duz_yuzeyde_dogru():
    """Doğuya doğru %10 eğimli düzlem: yeni yöntem ~5.7°, eski yöntem cos(enlem)'i bilmediği için sapar."""
    from egim_karsilastirma import eski_egim
    from hesaplamalar import egim_hesapla
    lat = 37.0
    dx = 100 * math.cos(math.radians(lat))       # 0.0009° boylam ≈ 80 m
    y = {"merkez": 100, "kuzey": 100, "guney": 100, "dogu": 100 + 0.1 * dx, "bati": 100 - 0.1 * dx}
    assert egim_hesapla(y, 100, lat=lat) == pytest.approx(math.degrees(math.atan(0.1)), abs=0.1)
    assert eski_egim(y) < egim_hesapla(y, 100, lat=lat)


# --- Model metrikleri -----------------------------------------------------------
def test_ust_dilim_metrigi():
    from model_egitimi import ust_dilim
    y = np.array([1, 0, 0, 0, 0, 0, 0, 0, 0, 1])
    p = np.array([0.9, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.05])
    u = ust_dilim(y, p, oran=0.1)
    assert u["alarm_sayisi"] == 1 and u["yakalanan"] == 1
    assert u["recall"] == 0.5 and u["precision"] == 1.0 and u["lift"] == pytest.approx(5.0)


def test_risk_servisi_kapsam_disinda_kurala_duser():
    from risk_modeli import risk_tahmini
    r = risk_tahmini(39.9, 32.8, sicaklik=35, nem=20, ruzgar=30, egim=10)   # Ankara: bbox dışı
    assert r["yontem"] == "kural_v2" and r["neden"]
    assert 0 <= r["skor"] <= 1 and r["seviye"]


def test_risk_servisi_parametresiz_bos_donmez(monkeypatch):
    import risk_modeli
    def ag_yok(_):
        raise ConnectionError("test: ağ yok")
    monkeypatch.setattr(risk_modeli, "hava_ve_fwi", ag_yok)
    r = risk_modeli.risk_tahmini(39.9, 32.8)
    assert r["yontem"] == "yok" and "not" in r


def test_gecmis_gun_geri_oynatma():
    """Sezon dışı demo için: geçmiş bir günde model tüm hücreleri skorlar, gerçek yangınları işaretler."""
    import os
    import risk_modeli
    if risk_modeli.model_yukle() is None or not os.path.exists(os.path.join(risk_modeli.CIKTI, "veri_seti.csv.gz")):
        pytest.skip("model/veri seti yok")
    h = risk_modeli.gecmis_risk_haritasi("2021-08-03")
    assert 150 < len(h) <= 208  # o gün yangını süren hücreler veri setinden çıkarılmıştı
    assert all(0 <= x["olasilik"] <= 1 for x in h)
    ort = sum(x["goreli_risk"] for x in h) / len(h)
    assert ort > 2  # Muğla yangın haftası: taban riskin belirgin üstü
    with pytest.raises(ValueError):
        risk_modeli.gecmis_risk_haritasi("2021-12-25")  # sezon dışı → veri setinde yok
