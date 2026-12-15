"""AteşKes — OSM yol ağından yönlü graf (Ay 4, Hafta 13).

Sultan. Hafta 3'teki 5 düğümlü elle kurulmuş graf yerine gerçek OSM yol ağı.

Neden yeni bir Overpass sorgusu (backend/yol_verisi.py yetmiyor mu)?
  yol_verisi.py `out geom` kullanıyor: her yolun koordinatlarını veriyor ama
  DÜĞÜM KİMLİKLERİNİ vermiyor. Kavşakta iki yolun aynı düğümü paylaştığını
  bilmeden graf kurulamaz (rota kavşakta dönemez). Burada `(._;>;); out body;`
  ile düğüm kimlikleri alınıyor → yollar kavşaklarda gerçekten birleşiyor.

Graf: networkx.DiGraph (YÖNLÜ), çünkü
  * tek yönlü yollar (oneway=yes) var,
  * yokuş yukarı ve yokuş aşağı eğim aynı segmentte zıt işaretli
    (ağır itfaiye aracı için yokuş yukarı %15 ile yokuş aşağı %15 farklı).

Kenar öznitelikleri:
  uzunluk_m, yol_tipi (ana_yol | tali_yol | orman_yolu | servis), highway (OSM ham),
  egim_yuzde (işaretli; + = yokuş yukarı), osm_way_id
Düğüm öznitelikleri: lat, lon, z (yükseklik, m)
"""
from __future__ import annotations

import gzip
import json
import math
import time

import networkx as nx
import numpy as np

from hesaplamalar import haversine_mesafe

# Ana sunucu sık sık 429/502/504 dönüyor → sırayla denenen yedekler.
OVERPASS_URLLERI = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
HEADERS = {"User-Agent": "AtesKesProject/1.0 (Biz Teknopark on kulucka)"}

# Araçla geçilebilen OSM highway tipleri → AteşKes yol tipi.
# Not: backend/yol_verisi.py "path"i orman_yolu sayıyor; path yaya patikasıdır,
# araç rotasına girmemeli. Burada sadece araç yolları var.
HIGHWAY_TIPI = {
    "motorway": "ana_yol", "motorway_link": "ana_yol",
    "trunk": "ana_yol", "trunk_link": "ana_yol",
    "primary": "ana_yol", "primary_link": "ana_yol",
    "secondary": "tali_yol", "secondary_link": "tali_yol",
    "tertiary": "tali_yol", "tertiary_link": "tali_yol",
    "unclassified": "tali_yol", "residential": "tali_yol", "living_street": "tali_yol",
    "service": "servis",
    "track": "orman_yolu",
}


# ---------------------------------------------------------------------------
# Overpass
# ---------------------------------------------------------------------------

def _overpass(sorgu: str, deneme: int = 6) -> dict:
    import requests
    son_hata = None
    for i in range(deneme):
        url = OVERPASS_URLLERI[i % len(OVERPASS_URLLERI)]
        try:
            r = requests.post(url, data={"data": sorgu}, headers=HEADERS, timeout=180)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # 429/504 sık görülür
            son_hata = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Overpass cevap vermedi: {son_hata}")


def osm_yollari_cek(min_lat, min_lon, max_lat, max_lon) -> dict:
    tipler = "|".join(HIGHWAY_TIPI)
    sorgu = f"""
    [out:json][timeout:120];
    way["highway"~"^({tipler})$"]["access"!~"^(private|no)$"]({min_lat},{min_lon},{max_lat},{max_lon});
    (._;>;);
    out body;
    """
    return _overpass(sorgu)


# Kritik alan tipleri (öncelik ağırlıkları hesaplamalar.ONCELIK_AGIRLIKLARI'nda)
# + rota uç noktaları: itfaiye istasyonu (müdahale başlangıcı) ve
# AFAD toplanma alanı (tahliye hedefi).
_KRITIK_ETIKETLER = [
    ('amenity', 'hospital', 'hastane'),
    ('amenity', 'clinic', 'saglik_ocagi'),
    ('amenity', 'school', 'okul'),
    ('amenity', 'kindergarten', 'okul'),
    ('amenity', 'nursing_home', 'huzurevi'),
    ('social_facility', 'nursing_home', 'huzurevi'),
    ('place', 'village', 'koy'),
    ('place', 'neighbourhood', 'mahalle'),
    ('place', 'hamlet', 'koy'),
    ('tourism', 'hotel', 'otel'),
    ('tourism', 'camp_site', 'kamp'),
    ('amenity', 'fire_station', 'itfaiye'),
    ('emergency', 'assembly_point', 'toplanma_alani'),
]


def osm_noktalari_cek(min_lat, min_lon, max_lat, max_lon) -> list[dict]:
    """Bbox içindeki kritik alanları, itfaiye istasyonlarını ve toplanma alanlarını çeker."""
    bb = f"({min_lat},{min_lon},{max_lat},{max_lon})"
    parcalar = "\n".join(f'nwr["{k}"="{v}"]{bb};' for k, v, _ in _KRITIK_ETIKETLER)
    veri = _overpass(f"[out:json][timeout:120];({parcalar});out center tags;")
    sonuc, gorulen = [], set()
    for e in veri["elements"]:
        etiket = e.get("tags", {})
        tip = next((t for k, v, t in _KRITIK_ETIKETLER if etiket.get(k) == v), None)
        lat = e.get("lat", e.get("center", {}).get("lat"))
        lon = e.get("lon", e.get("center", {}).get("lon"))
        if tip is None or lat is None or (e["type"], e["id"]) in gorulen:
            continue
        gorulen.add((e["type"], e["id"]))
        sonuc.append({"osm_id": f'{e["type"][0]}{e["id"]}', "tip": tip,
                      "isim": etiket.get("name", "isimsiz"), "lat": lat, "lon": lon})
    return sonuc


# ---------------------------------------------------------------------------
# Graf kurma
# ---------------------------------------------------------------------------

def _yon_bolgesi(komsu, z, baslangic, yasak, pencere_m):
    """`baslangic` düğümünden, `yasak` düğüme geri dönmeden yol boyunca en fazla
    pencere_m uzaklıktaki düğümlerin ortalama yüksekliği ve ortalama uzaklığı."""
    import heapq
    mesafe = {baslangic: 0.0}
    kuyruk = [(0.0, baslangic)]
    while kuyruk:
        d, n = heapq.heappop(kuyruk)
        if d > mesafe.get(n, math.inf):
            continue
        for m, L in komsu[n]:
            if m == yasak:
                continue
            nd = d + L
            if nd <= pencere_m and nd < mesafe.get(m, math.inf):
                mesafe[m] = nd
                heapq.heappush(kuyruk, (nd, m))
    zs = [z[n] for n in mesafe]
    return sum(zs) / len(zs), sum(mesafe.values()) / len(mesafe)


def egimleri_hesapla(G: nx.DiGraph, pencere_m: float = 60.0):
    """Her kenarın eğimini (%) gürültüye dayanıklı biçimde yeniden hesaplar.

    Sorun: DEM 30 m çözünürlüklü, OSM'de kenarların çoğu 5-30 m. Uçlardaki
    yükseklik farkını kenar boyuna bölmek (2 m / 10 m = %20) sahte dik
    yokuşlar üretir.
    Çözüm: u→v kenarı için v'nin İLERİSİNDEKİ (u'ya dönmeden) ve u'nun
    GERİSİNDEKİ (v'ye gitmeden) pencere_m'lik yol parçalarının ortalama
    yüksekliği alınır:  eğim = (z_ileri - z_geri) / (L + d_ileri + d_geri).
    Sabit eğimli düz bir yolda bu tam olarak gerçek eğimi verir, ama taban
    uzunluğu ~2·pencere olduğu için piksel gürültüsü bastırılır.
    Düğümlerin `z` özniteliği (ham DEM yüksekliği) kullanılır.
    """
    komsu = {n: [] for n in G.nodes}
    for u, v, d in G.edges(data=True):
        komsu[u].append((v, d["uzunluk_m"]))
        komsu[v].append((u, d["uzunluk_m"]))
    z = {n: d["z"] for n, d in G.nodes(data=True)}
    for u, v, d in G.edges(data=True):
        z_ileri, d_ileri = _yon_bolgesi(komsu, z, v, u, pencere_m)
        z_geri, d_geri = _yon_bolgesi(komsu, z, u, v, pencere_m)
        d["egim_yuzde"] = round((z_ileri - z_geri) / (d["uzunluk_m"] + d_ileri + d_geri) * 100, 1)
    return G


def graf_kur(osm: dict, dem=None, egim_penceresi_m: float = 60.0, sadece_en_buyuk_bilesen: bool = True) -> nx.DiGraph:
    dugumler = {e["id"]: (e["lat"], e["lon"]) for e in osm["elements"] if e["type"] == "node"}
    G = nx.DiGraph()

    for e in osm["elements"]:
        if e["type"] != "way":
            continue
        etiket = e.get("tags", {})
        highway = etiket.get("highway")
        tip = HIGHWAY_TIPI.get(highway)
        ids = [n for n in e.get("nodes", []) if n in dugumler]
        if tip is None or len(ids) < 2:
            continue

        oneway = etiket.get("oneway")
        ileri = True
        geri = oneway not in ("yes", "true", "1") and highway not in ("motorway",) and etiket.get("junction") != "roundabout"
        if oneway == "-1":
            ids = ids[::-1]

        koord = [dugumler[n] for n in ids]
        parca = [haversine_mesafe(*koord[i], *koord[i + 1]) for i in range(len(ids) - 1)]

        for i, n in enumerate(ids):
            if n not in G:
                z = dem.yukseklik_al(*koord[i]) if dem is not None else 0.0
                G.add_node(n, lat=koord[i][0], lon=koord[i][1], z=round(float(z), 1))

        for i in range(len(ids) - 1):
            u, v, L = ids[i], ids[i + 1], parca[i]
            if L < 0.5:
                continue
            ortak = dict(uzunluk_m=round(L, 1), yol_tipi=tip, highway=highway, osm_way_id=e["id"],
                         isim=etiket.get("name", ""))
            if ileri:
                G.add_edge(u, v, egim_yuzde=0.0, **ortak)
            if geri:
                G.add_edge(v, u, egim_yuzde=0.0, **ortak)

    if sadece_en_buyuk_bilesen and G.number_of_nodes():
        # Güçlü bağlı en büyük bileşen: her düğümden her düğüme gidilebilir.
        en_buyuk = max(nx.strongly_connected_components(G), key=len)
        G = G.subgraph(en_buyuk).copy()
    if dem is not None:
        egimleri_hesapla(G, egim_penceresi_m)
    return G


# ---------------------------------------------------------------------------
# Snapshot (demo/test için internetsiz çalışma)
# ---------------------------------------------------------------------------

def graf_kaydet(G: nx.DiGraph, yol: str):
    veri = {
        "dugumler": [[n, d["lat"], d["lon"], d["z"]] for n, d in G.nodes(data=True)],
        "kenarlar": [[u, v, d["uzunluk_m"], d["yol_tipi"], d["highway"], d["egim_yuzde"], d["osm_way_id"], d["isim"]]
                     for u, v, d in G.edges(data=True)],
    }
    with gzip.open(yol, "wt", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, separators=(",", ":"))


def graf_yukle(yol: str) -> nx.DiGraph:
    with gzip.open(yol, "rt", encoding="utf-8") as f:
        veri = json.load(f)
    G = nx.DiGraph()
    for n, lat, lon, z in veri["dugumler"]:
        G.add_node(n, lat=lat, lon=lon, z=z)
    for u, v, L, tip, hw, egim, wid, isim in veri["kenarlar"]:
        G.add_edge(u, v, uzunluk_m=L, yol_tipi=tip, highway=hw, egim_yuzde=egim, osm_way_id=wid, isim=isim)
    return G


# ---------------------------------------------------------------------------
# En yakın düğüm
# ---------------------------------------------------------------------------

class DugumBulucu:
    """Bir koordinata en yakın graf düğümünü bulur (vektörize, ~ms)."""

    def __init__(self, G: nx.DiGraph):
        self.idler = list(G.nodes)  # düz liste: düğüm kimliği tamsayı da olabilir, tuple da
        self.lat = np.array([G.nodes[n]["lat"] for n in self.idler])
        self.lon = np.array([G.nodes[n]["lon"] for n in self.idler])
        self._coslat = math.cos(math.radians(float(self.lat.mean()))) if len(self.lat) else 1.0

    def en_yakin(self, lat: float, lon: float, kosul=None):
        """Döner: (düğüm_id, mesafe_m). kosul(düğüm_id) verilirse sadece True olanlar."""
        d2 = (self.lat - lat) ** 2 + ((self.lon - lon) * self._coslat) ** 2
        sira = np.argsort(d2)
        for i in sira[:5000]:
            n = self.idler[i]
            if kosul is None or kosul(n):
                return n, haversine_mesafe(lat, lon, float(self.lat[i]), float(self.lon[i]))
        return None, math.inf
