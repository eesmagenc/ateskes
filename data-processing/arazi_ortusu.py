"""AteşKes — Arazi örtüsü / yakıt modülü (Ay 2 Hafta 5: "uydu verisinden hangi değişkenler
çıkarılabilir", Ay 3 Hafta 9: bitki örtüsü feature'ı).

Kaynak: ESA WorldCover 2021 v200 (Sentinel-1 + Sentinel-2 tabanlı, 10 m, ücretsiz,
anahtarsız, AWS'de Cloud-Optimized GeoTIFF). Pencereli okuma yapıldığı için yalnızca
istenen bölgenin baytları indirilir.

Neden önemli? Yayılım modelinin ilk sürümü yakıtı bilmiyordu: tehdit denize ve şehir
merkezine de ormana olduğu gibi yayılıyordu. Arazi örtüsüyle:
  * yangının kendi yayılma hızı bulunduğu yerin yakıtına göre ölçeklenir,
  * bir noktanın tehdidi çevresindeki (≈300 m) yanabilir örtü oranına göre ölçeklenir
    (orman-yerleşim ara yüzü: ormana bitişik otel risktedir, sahildeki otel daha az).
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass

import numpy as np

WORLDCOVER_URL = ("https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                  "ESA_WorldCover_10m_2021_v200_{tile}_Map.tif")

SINIFLAR = {10: "agac", 20: "cali_maki", 30: "cayir", 40: "tarim", 50: "yerlesim",
            60: "ciplak", 70: "kar", 80: "su", 90: "sulak_alan", 95: "mangrov", 100: "yosun"}

# Yakıt çarpanı: Akdeniz kızılçam ormanı ve makilik en yanıcı sınıflar.
# Kaynak: EFFIS/Akdeniz yangın literatüründeki genel yanıcılık sıralaması; kalibre değil.
YAKIT = {10: 1.0, 20: 1.0, 30: 0.7, 40: 0.35, 50: 0.1, 60: 0.05, 70: 0.0, 80: 0.0,
         90: 0.15, 95: 0.2, 100: 0.1, 0: 0.0}


def _tile_adi(lat, lon):
    la = int(math.floor(lat / 3) * 3)
    lo = int(math.floor(lon / 3) * 3)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


@dataclass
class AraziOrtusu:
    """Düzenli enlem/boylam ızgarasında sınıf rasteri (EPSG:4326)."""
    sinif: np.ndarray       # uint8, satır güneye artar
    min_lat: float
    min_lon: float
    max_lat: float
    max_lon: float

    def __post_init__(self):
        h, w = self.sinif.shape
        self.dlat = (self.max_lat - self.min_lat) / h
        self.dlon = (self.max_lon - self.min_lon) / w
        lut = np.zeros(256, dtype=np.float32)
        for k, v in YAKIT.items():
            lut[k] = v
        self.yakit = lut[self.sinif]
        self._ortalama_cache = {}

    def _indeks(self, lat, lon):
        h, w = self.sinif.shape
        r = int((self.max_lat - lat) / self.dlat)
        c = int((lon - self.min_lon) / self.dlon)
        return min(max(r, 0), h - 1), min(max(c, 0), w - 1)

    def sinif_al(self, lat, lon) -> str:
        r, c = self._indeks(lat, lon)
        return SINIFLAR.get(int(self.sinif[r, c]), "bilinmiyor")

    def yakit_al(self, lat, lon) -> float:
        r, c = self._indeks(lat, lon)
        return float(self.yakit[r, c])

    def _kutu_ortalama(self, yaricap_m):
        """Integral görüntü ile her pikselde ±yarıçap kutusu içindeki ortalama yakıt."""
        if yaricap_m in self._ortalama_cache:
            return self._ortalama_cache[yaricap_m]
        orta_lat = (self.min_lat + self.max_lat) / 2
        ry = max(1, int(round(yaricap_m / (self.dlat * 111_320))))
        rx = max(1, int(round(yaricap_m / (self.dlon * 111_320 * math.cos(math.radians(orta_lat))))))
        a = np.pad(self.yakit, ((ry + 1, ry), (rx + 1, rx)), mode="edge").astype(np.float64)
        ii = a.cumsum(0).cumsum(1)
        h, w = self.yakit.shape
        toplam = (ii[2 * ry + 1:2 * ry + 1 + h, 2 * rx + 1:2 * rx + 1 + w] - ii[0:h, 2 * rx + 1:2 * rx + 1 + w]
                  - ii[2 * ry + 1:2 * ry + 1 + h, 0:w] + ii[0:h, 0:w])
        ort = (toplam / ((2 * ry + 1) * (2 * rx + 1))).astype(np.float32)
        self._ortalama_cache[yaricap_m] = ort
        return ort

    def yakit_orani(self, lat, lon, yaricap_m=300.0) -> float:
        """Noktanın çevresindeki (kare, ±yarıçap) ortalama yakıt çarpanı (0-1)."""
        r, c = self._indeks(lat, lon)
        return float(self._kutu_ortalama(yaricap_m)[r, c])

    def sinif_oranlari(self, min_lat, min_lon, max_lat, max_lon) -> dict:
        r0, c0 = self._indeks(max_lat, min_lon)
        r1, c1 = self._indeks(min_lat, max_lon)
        parca = self.sinif[r0:r1 + 1, c0:c1 + 1]
        v, n = np.unique(parca, return_counts=True)
        return {SINIFLAR.get(int(k), str(k)): float(x) / parca.size for k, x in zip(v, n)}

    # -- kaydet / yükle ----------------------------------------------------
    def kaydet(self, yol):
        np.savez_compressed(yol, sinif=self.sinif, bbox=np.array([self.min_lat, self.min_lon, self.max_lat, self.max_lon]))

    @classmethod
    def yukle(cls, yol) -> "AraziOrtusu":
        v = np.load(yol)
        return cls(v["sinif"], *[float(x) for x in v["bbox"]])


def arazi_indir(min_lat, min_lon, max_lat, max_lon, hedef_cozunurluk_m: float = 30.0) -> AraziOrtusu:
    """WorldCover'dan bbox'ı pencereli okur (tek 3°×3° karo içinde olmalı).
    hedef_cozunurluk_m: 10 m'lik veri overview'larla bu çözünürlüğe yaklaştırılır (en sık sınıf değil,
    GeoTIFF overview örneklemesi)."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds

    tile = _tile_adi(min_lat, min_lon)
    if tile != _tile_adi(max_lat - 1e-9, max_lon - 1e-9):
        raise ValueError("Bbox birden fazla WorldCover karosuna taşıyor; şimdilik desteklenmiyor.")
    with rasterio.open("/vsicurl/" + WORLDCOVER_URL.format(tile=tile)) as src:
        pencere = from_bounds(min_lon, min_lat, max_lon, max_lat, src.transform)
        olcek = max(1, int(round(hedef_cozunurluk_m / 10)))
        sinif = src.read(1, window=pencere, out_shape=(max(1, int(pencere.height / olcek)), max(1, int(pencere.width / olcek))),
                         resampling=Resampling.nearest)
    return AraziOrtusu(sinif.astype(np.uint8), min_lat, min_lon, max_lat, max_lon)
