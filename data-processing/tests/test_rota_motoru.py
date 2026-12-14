"""Sentetik verilerle DEM, yol ağı eğimi, yayılım, rota ve tahliye testleri (internetsiz, hızlı)."""
import math

import networkx as nx
import numpy as np
import pytest

from dem import DEM, _latlon_to_global_px
from hesaplamalar import haversine_mesafe
from rota import MaliyetAyarlari, RotaMotoru, rotalari_karsilastir, rotayi_yeniden_degerlendir
from tahliye import mudahale_noktasi, tahliye_listesi
from yayilim import TehditAlani, YanginNoktasi
from yol_agi import egimleri_hesapla

LAT0, LON0 = 36.85, 28.25
M_LAT = 1 / 111_320
M_LON = 1 / (111_320 * math.cos(math.radians(LAT0)))


# ---------------------------------------------------------------- DEM
def test_dem_kuzeye_artan_duzlem():
    z = 12
    gx, gy = _latlon_to_global_px(LAT0, LON0, z)
    satir = np.arange(60, dtype=np.float32)[::-1, None]  # kuzey (üst satır) daha yüksek
    dem = DEM(np.repeat(satir, 60, axis=1) * 3.0, int(gx) - 30, int(gy) - 30, z)
    # her piksel kuzeye 3 m → eğim = atan(3 / piksel_m)
    beklenen = math.degrees(math.atan(3.0 / dem.piksel_m))
    assert dem.egim_al(LAT0, LON0) == pytest.approx(beklenen, abs=0.2)
    assert dem.yukari_yon_al(LAT0, LON0) == pytest.approx(0, abs=1)
    assert dem.icinde_mi(LAT0, LON0)


# ---------------------------------------------------------------- yol eğimi
def test_yol_egimi_sabit_egimli_duz_yolda_dogru_ve_simetrik():
    G = nx.DiGraph()
    for i in range(20):  # 20 düğüm, 10 m aralık, her 10 m'de 1 m yükselen yol (%10)
        G.add_node(i, lat=LAT0 + i * 10 * M_LAT, lon=LON0, z=float(i))
    for i in range(19):
        G.add_edge(i, i + 1, uzunluk_m=10.0)
        G.add_edge(i + 1, i, uzunluk_m=10.0)
    egimleri_hesapla(G, pencere_m=40)
    for u, v, d in G.edges(data=True):
        assert d["egim_yuzde"] == pytest.approx(10.0 if v > u else -10.0, abs=0.2)


def test_yol_egimi_gurultuyu_bastiriyor():
    rng = np.random.default_rng(0)
    G = nx.DiGraph()
    for i in range(60):  # düz yol + ±2 m DEM gürültüsü, 8 m'lik kısa kenarlar
        G.add_node(i, lat=LAT0 + i * 8 * M_LAT, lon=LON0, z=float(rng.normal(0, 2)))
    for i in range(59):
        G.add_edge(i, i + 1, uzunluk_m=8.0)
    ham = max(abs(G.nodes[i + 1]["z"] - G.nodes[i]["z"]) / 8 * 100 for i in range(59))
    egimleri_hesapla(G, pencere_m=60)
    yumusak = max(abs(d["egim_yuzde"]) for *_, d in G.edges(data=True))
    assert ham > 40          # ham farkla sahte "çok dik" yokuşlar
    assert yumusak < ham / 3  # yeni yöntem bunları büyük ölçüde bastırıyor


# ---------------------------------------------------------------- yayılım
def test_duz_arazide_bas_yonu_ruzgarin_gittigi_yon():
    y = YanginNoktasi(LAT0, LON0, ruzgar_hizi=30, ruzgar_yonu=270)  # batıdan esiyor → doğuya
    assert y.bas_yonu() == 90
    assert y.yayilma_hizi(90) > 3 * y.yayilma_hizi(270)


def test_tehdit_mesafeyle_azalir_ve_yasak_bolge():
    y = YanginNoktasi(LAT0, LON0, ruzgar_hizi=20, ruzgar_yonu=0)  # kuzeyden → güneye
    T = TehditAlani([y], yasak_yaricap_m=200)
    assert T.tehdit(LAT0 - 100 * M_LAT, LON0) == 1.0
    yakin, uzak = T.tehdit(LAT0 - 800 * M_LAT, LON0), T.tehdit(LAT0 - 3000 * M_LAT, LON0)
    assert 1 > yakin > uzak > 0
    # Rüzgar altı (güney) tehdidi, rüzgar üstü (kuzey) tehdidinden büyük
    assert T.tehdit(LAT0 - 1500 * M_LAT, LON0) > T.tehdit(LAT0 + 1500 * M_LAT, LON0)
    assert T.ulasma_suresi_saat(LAT0 - 1500 * M_LAT, LON0) < T.ulasma_suresi_saat(LAT0 + 1500 * M_LAT, LON0)


def test_mudahale_noktasi_ruzgar_ustunde():
    y = YanginNoktasi(LAT0, LON0, ruzgar_hizi=30, ruzgar_yonu=0)  # kuzeyden esiyor
    lat, lon, yon = mudahale_noktasi(y, 600)
    assert lat > LAT0 and yon in range(0, 360)
    assert min(abs(yon - 0), abs(yon - 360)) <= 30


# ---------------------------------------------------------------- rota
def izgara(n=9, aralik=200.0, dik_kolon=None, dik_egim=0.0):
    """n×n ızgara yol ağı (aralık metre). dik_kolon verilirse o kolondaki dikey kenarlar dik."""
    G = nx.DiGraph()
    for i in range(n):
        for j in range(n):
            G.add_node((i, j), lat=LAT0 + i * aralik * M_LAT, lon=LON0 + j * aralik * M_LON, z=0.0)
    for i in range(n):
        for j in range(n):
            for di, dj in ((1, 0), (0, 1)):
                a, b = (i, j), (i + di, j + dj)
                if b not in G:
                    continue
                g = dik_egim if (dik_kolon is not None and j == dik_kolon and di == 1) else 0.0
                ortak = dict(uzunluk_m=aralik, yol_tipi="tali_yol", highway="tertiary", osm_way_id=0, isim="")
                G.add_edge(a, b, egim_yuzde=g, **ortak)
                G.add_edge(b, a, egim_yuzde=-g, **ortak)
    return G


def k(G, n):
    return G.nodes[n]["lat"], G.nodes[n]["lon"]


def test_yangin_yokken_en_kisa_yol_ve_astar_dijkstra_esit():
    G = izgara()
    M = RotaMotoru(G)
    r1 = M.rota_bul(*k(G, (0, 0)), *k(G, (8, 8)))
    r2 = M.rota_bul(*k(G, (0, 0)), *k(G, (8, 8)), sezgi_kullan=False)
    assert r1.bulundu and r1.uzunluk_m == pytest.approx(16 * 200, rel=1e-6)
    assert r1.maliyet == pytest.approx(r2.maliyet)
    assert r1.genisletilen_dugum <= r2.genisletilen_dugum


def test_rota_yanginin_icinden_gecmez():
    G = izgara()
    M = RotaMotoru(G)
    merkez = k(G, (4, 4))
    T = TehditAlani([YanginNoktasi(*merkez, ruzgar_hizi=10, ruzgar_yonu=0)], yasak_yaricap_m=450)
    r = M.rota_bul(*k(G, (4, 0)), *k(G, (4, 8)), T)
    assert r.bulundu
    for lat, lon in r.koordinatlar:
        assert haversine_mesafe(lat, lon, *merkez) > 450
    k_ = rotalari_karsilastir(M, k(G, (4, 0)), k(G, (4, 8)), T)
    assert k_["en_kisa"].uzunluk_m < k_["onerilen"].uzunluk_m
    assert any("tehdit" in a for a in k_["aciklama"])


def test_cok_dik_yol_kapatilir_hafif_dik_yol_cezalandirilir():
    G = izgara(n=5, dik_kolon=0, dik_egim=40.0)  # 0. kolon itfaiye için geçilemez
    M = RotaMotoru(G)
    r = M.rota_bul(*k(G, (0, 0)), *k(G, (4, 0)), profil="itfaiye")
    assert r.bulundu and r.maks_egim_yuzde < 32
    assert r.uzunluk_m > 4 * 200  # dolaşmak zorunda

    # Sınırın hemen üstü (%26) kapanmaz ama cezalandırılır; %40 kapanır.
    from rota import ARAC_PROFILLERI
    itf = ARAC_PROFILLERI["itfaiye"]
    M2 = RotaMotoru(izgara(n=3))
    kenar = dict(uzunluk_m=200.0, yol_tipi="tali_yol")
    duz = M2.kenar_maliyeti(0, 1, dict(kenar, egim_yuzde=0.0), itf, MaliyetAyarlari(), None)
    hafif = M2.kenar_maliyeti(0, 1, dict(kenar, egim_yuzde=26.0), itf, MaliyetAyarlari(), None)
    cok = M2.kenar_maliyeti(0, 1, dict(kenar, egim_yuzde=40.0), itf, MaliyetAyarlari(), None)
    assert hafif is not None and hafif[0] > 3 * duz[0]
    assert cok is None


def test_maliyet_hic_negatif_olmaz():
    G = izgara(n=5, dik_kolon=2, dik_egim=20)
    M = RotaMotoru(G)
    T = TehditAlani([YanginNoktasi(*k(G, (2, 2)), ruzgar_hizi=40, ruzgar_yonu=90)])
    from rota import ARAC_PROFILLERI
    for profil in ARAC_PROFILLERI.values():
        for u, v, d in G.edges(data=True):
            km = M.kenar_maliyeti(u, v, d, profil, MaliyetAyarlari(), T)
            assert km is None or (km[0] > 0 and km[1] > 0)


def test_tum_yollar_kapaliysa_rota_bulunamaz():
    G = izgara(n=3)
    M = RotaMotoru(G)
    T = TehditAlani([YanginNoktasi(*k(G, (1, 1)), ruzgar_hizi=10, ruzgar_yonu=0)], yasak_yaricap_m=5000)
    r = M.rota_bul(*k(G, (0, 0)), *k(G, (2, 2)), T)
    assert not r.bulundu and r.aciklama


def test_dinamik_rota_kesilince_algilanir():
    G = izgara()
    M = RotaMotoru(G)
    bas, hedef = k(G, (0, 4)), k(G, (8, 4))
    eski = M.rota_bul(*bas, *hedef)
    # Yangın eski rotanın tam ortasında çıkıyor
    T = TehditAlani([YanginNoktasi(*k(G, (4, 4)), ruzgar_hizi=10, ruzgar_yonu=0)], yasak_yaricap_m=250)
    d = rotayi_yeniden_degerlendir(M, eski, T, hedef)
    assert d["durum"] == "kesildi" and d["yeni"].bulundu
    assert d["yeni"].dugumler != eski.dugumler


# ---------------------------------------------------------------- tahliye
def test_tahliye_listesi_oncelik_ve_tehdite_gore_siralar():
    G = izgara()
    M = RotaMotoru(G)
    yangin = k(G, (4, 1))
    T = TehditAlani([YanginNoktasi(*yangin, ruzgar_hizi=25, ruzgar_yonu=270)])  # doğuya yayılıyor
    alanlar = [
        {"isim": "Hastane-yakın", "tip": "hastane", "lat": k(G, (4, 3))[0], "lon": k(G, (4, 3))[1]},
        {"isim": "Otel-yakın", "tip": "otel", "lat": k(G, (4, 3))[0], "lon": k(G, (4, 3))[1] + 1e-5},
        {"isim": "Okul-uzak", "tip": "okul", "lat": k(G, (0, 8))[0], "lon": k(G, (0, 8))[1]},
        {"isim": "İtfaiye", "tip": "itfaiye", "lat": k(G, (8, 8))[0], "lon": k(G, (8, 8))[1]},
    ]
    kayitlar, rotalar = tahliye_listesi(M, alanlar, T)
    isimler = [x.isim for x in kayitlar]
    assert "İtfaiye" not in isimler                     # rota ucu, kritik alan değil
    assert isimler.index("Hastane-yakın") < isimler.index("Otel-yakın")  # aynı tehdit → yüksek öncelik önce
    for x in kayitlar:
        assert x.tahliye_skoru == pytest.approx(round(x.oncelik * x.tehdit, 3), abs=1e-3)
        if x.guvenlik_payi_dk is not None and x.guvenlik_payi_dk < 0:
            assert x.durum == "ACIL"
