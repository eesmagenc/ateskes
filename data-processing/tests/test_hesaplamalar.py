import math

import pytest

from hesaplamalar import (
    YON_ACISI, aciyi_yone_cevir, egim_hesapla, egim_yonu_belirle, egim_yonu_derece,
    risk_skoru, ruzgar_egime_uyumlu_mu, tahliye_skoru, yayilma_hizi_belirle,
)


def duzlem(kuzey_egim=0.0, dogu_egim=0.0, d=100, lat=37.0):
    """Eğimi bilinen bir düzlemden 5 nokta (merkez + 4 komşu) üretir."""
    dx = d * math.cos(math.radians(lat))
    return {"merkez": 100.0, "kuzey": 100 + kuzey_egim * d, "guney": 100 - kuzey_egim * d,
            "dogu": 100 + dogu_egim * dx, "bati": 100 - dogu_egim * dx}


def test_duz_arazi_egimi_sifir():
    assert egim_hesapla(duzlem()) == 0.0
    assert egim_yonu_belirle(duzlem()) == "duz"


def test_bilinen_egim_kuzeye():
    # %10 eğim → atan(0.1) = 5.7°
    assert egim_hesapla(duzlem(kuzey_egim=0.1)) == pytest.approx(5.7, abs=0.1)
    assert egim_yonu_belirle(duzlem(kuzey_egim=0.1)) == "kuzey"


def test_boylam_mesafesi_enleme_gore_duzeltiliyor():
    # Doğu yönünde %20 eğim; komşular 0.0009° boylam ofsetinde (Muğla'da ~80 m)
    y = duzlem(dogu_egim=0.2, lat=37.0)
    assert egim_hesapla(y, lat=37.0) == pytest.approx(math.degrees(math.atan(0.2)), abs=0.1)
    assert egim_yonu_belirle(y, lat=37.0) == "dogu"


def test_egim_yonu_8_yon():
    assert egim_yonu_derece(duzlem(kuzey_egim=0.1, dogu_egim=0.1)) == pytest.approx(45, abs=0.5)
    assert aciyi_yone_cevir(45) == "kuzeydogu"
    assert aciyi_yone_cevir(350) == "kuzey"
    assert set(YON_ACISI) >= {"kuzey", "dogu", "guney", "bati"}  # DB'deki eski 4 yönlü değerler hâlâ geçerli


def test_risk_skoru_0_1_araliginda_ve_anlamli():
    assert 0 <= risk_skoru(-10, 0, 100, 0) <= 0.05
    assert risk_skoru(45, 80, 5, 40) == pytest.approx(1.0)
    # Eski formül en kötü koşulda bile 0.31 veriyordu; yeni formül kritik seviyeye çıkmalı
    assert risk_skoru(40, 50, 10, 30) > 0.9
    assert 0.55 < risk_skoru(35, 20, 30, 18.5) < 0.75
    assert risk_skoru(12, 5, 80, 5) < 0.15


@pytest.mark.parametrize("faktor", ["sicaklik", "ruzgar", "egim"])
def test_risk_monoton_artar(faktor):
    taban = dict(sicaklik=25, ruzgar_hizi=15, nem=40, egim_derece=10)
    anahtar = {"sicaklik": "sicaklik", "ruzgar": "ruzgar_hizi", "egim": "egim_derece"}[faktor]
    yuksek = dict(taban, **{anahtar: taban[anahtar] + 10})
    assert risk_skoru(**yuksek) > risk_skoru(**taban)


def test_nem_artinca_risk_azalir():
    assert risk_skoru(30, 20, 70, 10) < risk_skoru(30, 20, 20, 10)


def test_yayilma_hizi_siniflari():
    assert yayilma_hizi_belirle(10, 0, False) == "yavas"
    assert yayilma_hizi_belirle(20, 0, False) == "orta"
    assert yayilma_hizi_belirle(40, 0, False) == "hizli"
    assert yayilma_hizi_belirle(20, 18, True) == "hizli"
    # Rüzgar yokuş yukarı esmiyorsa eğim etkisi daha az
    assert yayilma_hizi_belirle(15, 15, False) in ("yavas", "orta")


def test_ruzgar_egim_uyumu():
    # Güneyden esen rüzgar (180°) kuzeye gider → yokuş yukarı yön kuzeyse uyumlu
    assert ruzgar_egime_uyumlu_mu(180, "kuzey")
    assert not ruzgar_egime_uyumlu_mu(0, "kuzey")
    assert ruzgar_egime_uyumlu_mu(225, "kuzeydogu")
    assert ruzgar_egime_uyumlu_mu(180, 10.0)  # derece de kabul edilir
    assert not ruzgar_egime_uyumlu_mu(180, "duz")


def test_tahliye_skoru():
    assert tahliye_skoru(0.8, 1.0) == 0.8
