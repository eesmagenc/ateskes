"""AteşKes — Raster DEM (Sayısal Yükseklik Modeli) modülü.

Sultan — Ay 2 Hafta 7 hedefi ("SRTM 30 m benzeri DEM ile elevation/slope üret")
ve Ay 4 rota motorunun yol eğimi ihtiyacı için yazıldı.

Neden nokta-bazlı API yerine raster?
  * Open-Topo-Data genel API'si: 1 istek/sn, istek başına 100 konum, günde
    1000 istek. Bir yol ağında binlerce düğüm var → API ile pratik değil.
  * Raster bir kez indirilir, diske kaydedilir; sonra her nokta için yükseklik,
    eğim ve bakı (aspect) hesaplamak milisaniyeler sürer ve internet gerekmez
    (demo sırasında dış servis kesilse bile çalışır).

Veri kaynağı: AWS "Terrain Tiles" (Mapzen/Tilezen, terrarium formatı) —
ücretsiz, anahtar gerektirmez. Türkiye için kaynağı SRTM 30 m'dir.
Kodlama: yükseklik = (R * 256 + G + B / 256) - 32768  [metre]

Zoom 12'de piksel boyutu ≈ 38 m × cos(enlem) → Muğla'da ≈ 30 m (SRTM'nin
kendi çözünürlüğüyle aynı). Daha yüksek zoom yeni bilgi eklemez.
"""
from __future__ import annotations

import io
import math
import os
from dataclasses import dataclass

import numpy as np

TILE_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
TILE_PX = 256
EKVATOR_M_PER_PX_Z0 = 156543.03392  # web mercator, zoom 0'da ekvatorda 1 pikselin metre karşılığı


# ---------------------------------------------------------------------------
# Web Mercator yardımcıları
# ---------------------------------------------------------------------------

def _latlon_to_global_px(lat: float, lon: float, z: int) -> tuple[float, float]:
    """Enlem/boylamı, verilen zoom'daki global piksel koordinatına çevirir (x sağa, y aşağı)."""
    n = 2 ** z * TILE_PX
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(lat)
    y = (1.0 - math.log(math.tan(lat_r) + 1.0 / math.cos(lat_r)) / math.pi) / 2.0 * n
    return x, y


def _global_px_to_latlon(x: float, y: float, z: int) -> tuple[float, float]:
    n = 2 ** z * TILE_PX
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


# ---------------------------------------------------------------------------
# DEM sınıfı
# ---------------------------------------------------------------------------

@dataclass
class DEM:
    """Bir bounding box'ı kaplayan yükseklik rasteri.

    yukseklik: (satır, sütun) metre cinsinden float32 dizi. Satır güneye, sütun doğuya artar.
    x0, y0: dizinin sol-üst köşesinin global piksel koordinatı (zoom = z).
    """
    yukseklik: np.ndarray
    x0: int
    y0: int
    z: int

    def __post_init__(self):
        self.yukseklik = self.yukseklik.astype(np.float32)
        orta_lat, _ = _global_px_to_latlon(self.x0 + self.yukseklik.shape[1] / 2,
                                           self.y0 + self.yukseklik.shape[0] / 2, self.z)
        # Web mercator'da piksel yerde kare: iki yönde de aynı metre karşılığı.
        self.piksel_m = EKVATOR_M_PER_PX_Z0 * math.cos(math.radians(orta_lat)) / 2 ** self.z
        self._egim = None
        self._yukari_yon = None

    # -- Sınırlar --------------------------------------------------------
    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """(min_lat, min_lon, max_lat, max_lon)"""
        h, w = self.yukseklik.shape
        max_lat, min_lon = _global_px_to_latlon(self.x0, self.y0, self.z)
        min_lat, max_lon = _global_px_to_latlon(self.x0 + w, self.y0 + h, self.z)
        return min_lat, min_lon, max_lat, max_lon

    def icinde_mi(self, lat: float, lon: float) -> bool:
        min_lat, min_lon, max_lat, max_lon = self.bbox
        return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon

    # -- Örnekleme -------------------------------------------------------
    def _ornekle(self, dizi: np.ndarray, lat: float, lon: float) -> float:
        """Bilineer enterpolasyon. Piksel merkezleri x+0.5'te kabul edilir."""
        gx, gy = _latlon_to_global_px(lat, lon, self.z)
        c = gx - self.x0 - 0.5
        r = gy - self.y0 - 0.5
        h, w = dizi.shape
        c = min(max(c, 0.0), w - 1.000001)
        r = min(max(r, 0.0), h - 1.000001)
        c0, r0 = int(c), int(r)
        fc, fr = c - c0, r - r0
        ust = dizi[r0, c0] * (1 - fc) + dizi[r0, c0 + 1] * fc
        alt = dizi[r0 + 1, c0] * (1 - fc) + dizi[r0 + 1, c0 + 1] * fc
        return float(ust * (1 - fr) + alt * fr)

    def yukseklik_al(self, lat: float, lon: float) -> float:
        return self._ornekle(self.yukseklik, lat, lon)

    # -- Eğim / bakı -----------------------------------------------------
    def _turev_hesapla(self):
        if self._egim is not None:
            return
        # np.gradient merkezi fark kullanır: (z[i+1] - z[i-1]) / (2*d)
        d_satir, d_sutun = np.gradient(self.yukseklik, self.piksel_m)
        dz_dogu = d_sutun
        dz_kuzey = -d_satir  # satır güneye arttığı için işaret ters
        self._egim = np.degrees(np.arctan(np.hypot(dz_dogu, dz_kuzey))).astype(np.float32)
        # Yokuş yukarı yön: gradyan vektörünün pusula açısı (0=K, 90=D)
        self._yukari_yon = (np.degrees(np.arctan2(dz_dogu, dz_kuzey)) % 360).astype(np.float32)

    def egim_al(self, lat: float, lon: float) -> float:
        """Arazi eğimi (derece)."""
        self._turev_hesapla()
        return self._ornekle(self._egim, lat, lon)

    def yukari_yon_al(self, lat: float, lon: float) -> float:
        """Yokuş yukarı yönün pusula açısı (0=kuzey, 90=doğu). Açılar enterpole
        edilemeyeceği için en yakın piksel kullanılır."""
        self._turev_hesapla()
        gx, gy = _latlon_to_global_px(lat, lon, self.z)
        h, w = self._yukari_yon.shape
        r = min(max(int(gy - self.y0), 0), h - 1)
        c = min(max(int(gx - self.x0), 0), w - 1)
        return float(self._yukari_yon[r, c])

    # -- Kaydet / yükle --------------------------------------------------
    def kaydet(self, yol: str):
        os.makedirs(os.path.dirname(yol) or ".", exist_ok=True)
        # Yükseklikleri desimetre hassasiyetinde int32 saklamak dosyayı küçültür.
        np.savez_compressed(yol, yukseklik_dm=np.round(self.yukseklik * 10).astype(np.int32),
                            x0=self.x0, y0=self.y0, z=self.z)

    @classmethod
    def yukle(cls, yol: str) -> "DEM":
        v = np.load(yol)
        return cls(v["yukseklik_dm"].astype(np.float32) / 10.0, int(v["x0"]), int(v["y0"]), int(v["z"]))


# ---------------------------------------------------------------------------
# İndirme
# ---------------------------------------------------------------------------

def _karo_indir(z: int, x: int, y: int, onbellek_klasoru: str | None) -> np.ndarray:
    import requests
    from PIL import Image

    yol = None
    if onbellek_klasoru:
        yol = os.path.join(onbellek_klasoru, f"{z}_{x}_{y}.png")
        if os.path.exists(yol):
            with open(yol, "rb") as f:
                veri = f.read()
        else:
            veri = None
    else:
        veri = None

    if veri is None:
        r = requests.get(TILE_URL.format(z=z, x=x, y=y), timeout=30)
        r.raise_for_status()
        veri = r.content
        if yol:
            os.makedirs(onbellek_klasoru, exist_ok=True)
            with open(yol, "wb") as f:
                f.write(veri)

    rgb = np.asarray(Image.open(io.BytesIO(veri)).convert("RGB"), dtype=np.float64)
    return (rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256) - 32768


def dem_indir(min_lat, min_lon, max_lat, max_lon, z: int = 12, onbellek_klasoru: str | None = None) -> DEM:
    """Bbox'ı kaplayan karoları indirip tek bir DEM'e birleştirir ve bbox'a kırpar."""
    gx0, gy0 = _latlon_to_global_px(max_lat, min_lon, z)  # sol-üst
    gx1, gy1 = _latlon_to_global_px(min_lat, max_lon, z)  # sağ-alt
    tx0, ty0 = int(gx0 // TILE_PX), int(gy0 // TILE_PX)
    tx1, ty1 = int(gx1 // TILE_PX), int(gy1 // TILE_PX)

    satirlar = []
    for ty in range(ty0, ty1 + 1):
        satirlar.append(np.hstack([_karo_indir(z, tx, ty, onbellek_klasoru) for tx in range(tx0, tx1 + 1)]))
    mozaik = np.vstack(satirlar)

    # Kırpma (eğim hesabında kenar etkisi olmasın diye 2 piksel pay bırak)
    pay = 2
    c0 = max(int(gx0) - tx0 * TILE_PX - pay, 0)
    r0 = max(int(gy0) - ty0 * TILE_PX - pay, 0)
    c1 = min(int(math.ceil(gx1)) - tx0 * TILE_PX + pay, mozaik.shape[1])
    r1 = min(int(math.ceil(gy1)) - ty0 * TILE_PX + pay, mozaik.shape[0])
    return DEM(mozaik[r0:r1, c0:c1], tx0 * TILE_PX + c0, ty0 * TILE_PX + r0, z)
