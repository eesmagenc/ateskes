"""AteşKes — Yangın tehdit alanı (yayılım) modeli.

Sultan — Ay 3 Hafta 10 (yayılım yönü/hızı) ve Ay 4 rota motorunun girdisi.

Ayrım (önemli):
  * risk_skoru (hesaplamalar.py) → bir noktanın hava+arazi koşullarında
    "yangın çıkarsa ne kadar kötü olur" skoru.
  * tehdit (bu modül) → AKTİF bir yangının, belirli bir zaman ufku içinde
    bir noktaya ulaşma olasılığına benzeyen 0-1 değer. Rota ve tahliye bunu kullanır.

Model (basitleştirilmiş, açıklanabilir — Rothermel değil):
  1. Yangının baz yayılma hızı R0 (m/saat) yakıt kuruluğundan (sıcaklık+nem) türetilir.
  2. Rüzgar ve eğim çarpanları (hesaplamalar.yayilma_carpani) baş yönde tam,
     arka yönde 1'e inecek şekilde yöne bağlı uygulanır → eliptik tehdit alanı.
  3. ufuk_saat içinde o yönde katedilebilecek mesafe r(yön) = R0 · çarpan(yön) · ufuk.
  4. tehdit(p) = exp(-d / r(yön)).  d=0 → 1;  d=r → 0.37;  d=3r → 0.05.
  5. (Ay 3) Arazi örtüsü verilirse: tehdit × (0.1 + 0.9 · çevredeki yakıt oranı) — deniz ve
     şehir merkezi ormanla aynı tehdidi almaz. Yangının kendi hızı da yakıtla ölçeklenir.
  6. (Ay 3) Belirsizlik: yayılma hızına ±%35 bant → varış süresi "erken/orta/geç" ve
     tahmini çevre için iç/dış zarf.
Birden fazla yangın noktası varsa tehditler bağımsız olaylar gibi birleşir:
  1 - Π(1 - tehdit_i).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from hesaplamalar import (
    RISK_ARALIKLARI, YAYILMA_CARPANI_TAVANI, _normalize, aci_farki, egim_carpani,
    haversine_mesafe, risk_skoru, ruzgar_carpani,
)

# Baz yayılma hızı R0 (m/saat): RÜZGARSIZ, DÜZ arazide, sadece yakıt kuruluğuna
# (sıcaklık + nem) bağlı hız. Rüzgar ve eğim BURAYA GİRMEZ — onlar yöne bağlı
# çarpanlarla ayrıca uygulanır (v1'de risk_skoru üzerinden iki kez sayılıyordu
# ve ekstrem senaryoda 12 km/sa gibi fiziksel olmayan hızlar çıkıyordu).
# Rüzgarsız düz arazide orman yüzey yangını tipik olarak dakikada birkaç metre
# (≈100-500 m/sa) ilerler. Kalibrasyon: geçmiş yangın verisiyle (Ay 3 notu).
R0_MIN, R0_MAX = 100.0, 500.0


def kuruluk(sicaklik: float, nem: float) -> float:
    """0-1 yakıt kuruluğu göstergesi (sıcaklık ve bağıl nemden)."""
    return 0.5 * _normalize(sicaklik, *RISK_ARALIKLARI["sicaklik"]) + 0.5 * (1 - _normalize(nem, *RISK_ARALIKLARI["nem"]))


def baz_yayilma_hizi(kuruluk_degeri: float) -> float:
    return R0_MIN + (R0_MAX - R0_MIN) * min(max(kuruluk_degeri, 0.0), 1.0)


def _yon_agirligi(fark_derece: float) -> float:
    """Baş yönde 1, kanatlarda ~0.25, arkada 0. ((1+cos)/2)^2 — yumuşak elips."""
    return ((1 + math.cos(math.radians(fark_derece))) / 2) ** 2


def _kerteriz(lat1, lon1, lat2, lon2):
    """1'den 2'ye pusula açısı (derece)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(x, y)) % 360


@dataclass
class YanginNoktasi:
    """Tek bir aktif yangın noktası ve o noktadaki koşullar."""
    lat: float
    lon: float
    ruzgar_hizi: float           # km/s
    ruzgar_yonu: float           # meteorolojik: rüzgarın GELDİĞİ yön (0=kuzeyden)
    sicaklik: float = 30.0       # °C
    nem: float = 30.0            # %
    egim_derece: float = 0.0     # yangın noktasındaki arazi eğimi
    yukari_yon: float | None = None  # yokuş yukarı pusula açısı (None = düz)
    ad: str = ""
    yakit: float = 1.0           # yangın noktasının çevresindeki yakıt çarpanı (arazi_ortusu, 0-1)

    @property
    def ruzgar_gittigi_yon(self) -> float:
        return (self.ruzgar_yonu + 180) % 360

    @property
    def risk(self) -> float:
        return risk_skoru(self.sicaklik, self.ruzgar_hizi, self.nem, self.egim_derece)

    @property
    def R0(self) -> float:
        # Yakıtsız yerde (kayalık, yerleşim) yangın çok yavaş ilerler; tamamen 0 yapmıyoruz
        # çünkü ~30 m çözünürlükte karışık pikseller var.
        return baz_yayilma_hizi(kuruluk(self.sicaklik, self.nem)) * max(self.yakit, 0.1)

    def yon_carpani(self, kerteriz: float) -> float:
        """Verilen yöndeki yayılma hızının R0'a oranı (1 ile YAYILMA_CARPANI_TAVANI arası)."""
        w = ruzgar_carpani(self.ruzgar_hizi)
        c = 1 + (w - 1) * _yon_agirligi(aci_farki(kerteriz, self.ruzgar_gittigi_yon))
        if self.yukari_yon is not None and self.egim_derece > 0:
            s = egim_carpani(self.egim_derece)
            c *= 1 + (s - 1) * _yon_agirligi(aci_farki(kerteriz, self.yukari_yon))
        return min(c, YAYILMA_CARPANI_TAVANI)

    def yayilma_hizi(self, kerteriz: float) -> float:
        """m/saat"""
        return self.R0 * self.yon_carpani(kerteriz)

    def bas_yonu(self) -> float:
        """En hızlı yayılma yönü (pusula açısı) — 5°'lik taramayla."""
        return max(range(0, 360, 5), key=self.yon_carpani)


@dataclass
class TehditAlani:
    """Bir veya daha fazla yangın noktasının birleşik tehdit alanı."""
    yanginlar: list[YanginNoktasi]
    ufuk_saat: float = 1.0
    yasak_yaricap_m: float = 250.0  # bu mesafe içi araç için kesinlikle geçilemez
    arazi: object = None            # arazi_ortusu.AraziOrtusu (verilirse yakıta duyarlı)
    yakit_yaricap_m: float = 300.0
    belirsizlik: float = 0.35       # yayılma hızındaki göreli belirsizlik (±%35, Ay 3 Hafta 10)
    _cache: dict = field(default_factory=dict, repr=False)

    def yakit_carpani(self, lat: float, lon: float) -> float:
        """Noktanın çevresindeki yanabilir örtüye göre 0.1-1 arası çarpan (arazi yoksa 1)."""
        if self.arazi is None:
            return 1.0
        return 0.1 + 0.9 * self.arazi.yakit_orani(lat, lon, self.yakit_yaricap_m)

    def ulasma_suresi_saat(self, lat: float, lon: float, senaryo: str = "orta") -> float:
        """En hızlı yangının bu noktaya tahmini ulaşma süresi (saat).
        senaryo: "erken" (hız +belirsizlik), "orta", "gec" (hız −belirsizlik)."""
        k = {"erken": 1 + self.belirsizlik, "orta": 1.0, "gec": 1 - self.belirsizlik}[senaryo]
        en_az = math.inf
        yk = self.yakit_carpani(lat, lon)
        for y in self.yanginlar:
            d = haversine_mesafe(y.lat, y.lon, lat, lon)
            v = y.yayilma_hizi(_kerteriz(y.lat, y.lon, lat, lon)) * k * yk
            en_az = min(en_az, d / v)
        return en_az

    def tehdit(self, lat: float, lon: float) -> float:
        anahtar = (round(lat, 5), round(lon, 5))
        if anahtar in self._cache:
            return self._cache[anahtar]
        guvenli = 1.0
        for y in self.yanginlar:
            d = haversine_mesafe(y.lat, y.lon, lat, lon)
            if d <= self.yasak_yaricap_m:
                guvenli = 0.0
                break
            r = y.yayilma_hizi(_kerteriz(y.lat, y.lon, lat, lon)) * self.ufuk_saat
            guvenli *= 1 - math.exp(-d / r)
        t = 1 - guvenli
        if t < 1.0:
            t *= self.yakit_carpani(lat, lon)
        self._cache[anahtar] = t
        return t

    def yasak_mi(self, lat: float, lon: float) -> bool:
        return any(haversine_mesafe(y.lat, y.lon, lat, lon) <= self.yasak_yaricap_m for y in self.yanginlar)

    def izgara(self, min_lat, min_lon, max_lat, max_lon, adim=40):
        """Haritada ısı katmanı olarak çizmek için tehdit ızgarası (lat, lon, tehdit) listesi."""
        sonuc = []
        for lat in np.linspace(min_lat, max_lat, adim):
            for lon in np.linspace(min_lon, max_lon, adim):
                t = self.tehdit(float(lat), float(lon))
                if t > 0.02:
                    sonuc.append((round(float(lat), 5), round(float(lon), 5), round(t, 3)))
        return sonuc

    def tahmini_cevre(self, saat: float, nokta_sayisi: int = 72, carpan: float = 1.0):
        """Her yangın için `saat` sonra tahmini yangın sınırı (GeoJSON için [lon, lat] halkası).
        carpan: belirsizlik bandı için (ör. 1 ± belirsizlik). Yakıt etkisi ilk sürümde
        çevreye yansıtılmaz (elips, en kötü durum zarfıdır)."""
        halkalar = []
        for y in self.yanginlar:
            halka = []
            for i in range(nokta_sayisi + 1):
                b = 360 * i / nokta_sayisi
                d = y.yayilma_hizi(b) * saat * carpan
                lat = y.lat + d * math.cos(math.radians(b)) / 111_320
                lon = y.lon + d * math.sin(math.radians(b)) / (111_320 * math.cos(math.radians(y.lat)))
                halka.append([round(lon, 6), round(lat, 6)])
            halkalar.append(halka)
        return halkalar
