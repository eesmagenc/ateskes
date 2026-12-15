"""AteşKes — Kanada Orman Yangını Hava İndeksi (FWI) sistemi.

Sultan — Ay 3 Hafta 9 (feature engineering). Van Wagner (1987) "Development and structure
of the Canadian Forest Fire Weather Index System" denklemleri.

Neden FWI?
  * EFFIS (Avrupa Orman Yangını Bilgi Sistemi) ve birçok ülke bunu kullanıyor →
    jüriye "kendi uydurduğumuz ağırlıklar" değil, uluslararası standart.
  * Anlık hava değil, yakıtın GEÇMİŞ günlerdeki kuruma birikimini de izler
    (DMC ~2 hafta, DC ~2 ay hafızalı). "Son yağıştan beri kaç gün geçti" etkisi burada.

Girdiler (günlük, öğle saati değerleri): sıcaklık °C, bağıl nem %, rüzgar km/s,
24 saatlik yağış mm. Open-Meteo günlük verisiyle yaklaşık: T = günlük maksimum,
RH = günlük minimum, rüzgar = günlük ortalama (öğle değerine yakın) — bkz. VERI_STANDARDI.md.

Çıktılar:
  FFMC (ince ölü yakıt nemi, ~saatler), DMC (gevşek organik katman, ~2 hafta),
  DC (derin organik katman, ~2 ay), ISI (ilk yayılma), BUI (yanabilir yakıt), FWI.
EFFIS tehlike sınıfları (FWI): <5.2 çok düşük, 5.2-11.2 düşük, 11.2-21.3 orta,
21.3-38 yüksek, 38-50 çok yüksek, ≥50 ekstrem.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# DMC için etkin gün uzunluğu (Le) ve DC için gün uzunluğu ayarı (Lf), Kuzey yarıküre standardı
_LE = [6.5, 7.5, 9.0, 12.8, 13.9, 13.9, 12.4, 10.9, 9.4, 8.0, 7.0, 6.0]
_LF = [-1.6, -1.6, -1.6, 0.9, 3.8, 5.8, 6.4, 5.0, 2.4, 0.4, -1.6, -1.6]

BASLANGIC = {"ffmc": 85.0, "dmc": 6.0, "dc": 15.0}  # sezon başı standart değerler
EFFIS_SINIFLARI = [(5.2, "cok_dusuk"), (11.2, "dusuk"), (21.3, "orta"), (38.0, "yuksek"), (50.0, "cok_yuksek"),
                   (math.inf, "ekstrem")]


def ffmc_hesapla(ffmc0, T, H, W, rain):
    H = min(max(H, 0.0), 100.0)
    mo = 147.2 * (101.0 - ffmc0) / (59.5 + ffmc0)
    if rain > 0.5:
        rf = rain - 0.5
        if mo > 150.0:
            mo = (mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo)) * (1.0 - math.exp(-6.93 / rf))
                  + 0.0015 * (mo - 150.0) ** 2 * math.sqrt(rf))
        else:
            mo = mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo)) * (1.0 - math.exp(-6.93 / rf))
        mo = min(mo, 250.0)
    ed = 0.942 * H ** 0.679 + 11.0 * math.exp((H - 100.0) / 10.0) + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * H))
    if mo > ed:
        ko = 0.424 * (1.0 - (H / 100.0) ** 1.7) + 0.0694 * math.sqrt(W) * (1.0 - (H / 100.0) ** 8)
        kd = ko * 0.581 * math.exp(0.0365 * T)
        m = ed + (mo - ed) * 10.0 ** (-kd)
    else:
        ew = 0.618 * H ** 0.753 + 10.0 * math.exp((H - 100.0) / 10.0) + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * H))
        if mo < ew:
            k1 = 0.424 * (1.0 - ((100.0 - H) / 100.0) ** 1.7) + 0.0694 * math.sqrt(W) * (1.0 - ((100.0 - H) / 100.0) ** 8)
            kw = k1 * 0.581 * math.exp(0.0365 * T)
            m = ew - (ew - mo) * 10.0 ** (-kw)
        else:
            m = mo
    return min(max(59.5 * (250.0 - m) / (147.2 + m), 0.0), 101.0)


def dmc_hesapla(dmc0, T, H, rain, ay):
    T = max(T, -1.1)
    rk = 1.894 * (T + 1.1) * (100.0 - H) * _LE[ay - 1] * 1e-6
    if rain > 1.5:
        rw = 0.92 * rain - 1.27
        wmi = 20.0 + math.exp(5.6348 - dmc0 / 43.43)
        if dmc0 <= 33.0:
            b = 100.0 / (0.5 + 0.3 * dmc0)
        elif dmc0 <= 65.0:
            b = 14.0 - 1.3 * math.log(dmc0)
        else:
            b = 6.2 * math.log(dmc0) - 17.2
        wmr = wmi + 1000.0 * rw / (48.77 + b * rw)
        pr = 43.43 * (5.6348 - math.log(wmr - 20.0))
    else:
        pr = dmc0
    return max(pr, 0.0) + 100.0 * rk


def dc_hesapla(dc0, T, rain, ay):
    T = max(T, -2.8)
    pe = max((0.36 * (T + 2.8) + _LF[ay - 1]) / 2.0, 0.0)
    if rain > 2.8:
        rd = 0.83 * rain - 1.27
        qo = 800.0 * math.exp(-dc0 / 400.0)
        qr = qo + 3.937 * rd
        dr = max(400.0 * math.log(800.0 / qr), 0.0)
    else:
        dr = dc0
    return dr + pe


def isi_hesapla(ffmc, W):
    m = 147.2 * (101.0 - ffmc) / (59.5 + ffmc)
    ff = 91.9 * math.exp(-0.1386 * m) * (1.0 + m ** 5.31 / 4.93e7)
    return 0.208 * math.exp(0.05039 * W) * ff


def bui_hesapla(dmc, dc):
    if dmc <= 0.4 * dc:
        bui = 0.8 * dmc * dc / (dmc + 0.4 * dc) if (dmc + 0.4 * dc) > 0 else 0.0
    else:
        bui = dmc - (1.0 - 0.8 * dc / (dmc + 0.4 * dc)) * (0.92 + (0.0114 * dmc) ** 1.7)
    return max(bui, 0.0)


def fwi_hesapla(isi, bui):
    fd = 0.626 * bui ** 0.809 + 2.0 if bui <= 80.0 else 1000.0 / (25.0 + 108.64 * math.exp(-0.023 * bui))
    b = 0.1 * isi * fd
    return math.exp(2.72 * (0.434 * math.log(b)) ** 0.647) if b > 1.0 else b


def effis_sinifi(fwi):
    return next(ad for ust, ad in EFFIS_SINIFLARI if fwi < ust)


@dataclass
class FWIGunu:
    ffmc: float
    dmc: float
    dc: float
    isi: float
    bui: float
    fwi: float

    @property
    def sinif(self):
        return effis_sinifi(self.fwi)


def fwi_gun(onceki: dict, T, H, W, rain, ay) -> FWIGunu:
    ffmc = ffmc_hesapla(onceki["ffmc"], T, H, W, rain)
    dmc = dmc_hesapla(onceki["dmc"], T, H, rain, ay)
    dc = dc_hesapla(onceki["dc"], T, rain, ay)
    isi = isi_hesapla(ffmc, W)
    bui = bui_hesapla(dmc, dc)
    return FWIGunu(ffmc, dmc, dc, isi, bui, fwi_hesapla(isi, bui))


def fwi_seri(gunler, baslangic: dict | None = None) -> list[FWIGunu]:
    """gunler: [(ay, T, H, W, rain), ...] art arda günler. Döner: her gün için FWIGunu."""
    durum = dict(baslangic or BASLANGIC)
    sonuc = []
    for ay, T, H, W, rain in gunler:
        g = fwi_gun(durum, T, H, W, rain, ay)
        durum = {"ffmc": g.ffmc, "dmc": g.dmc, "dc": g.dc}
        sonuc.append(g)
    return sonuc


def fwi_risk_skoru(fwi: float) -> float:
    """FWI'yı EFFIS sınıf sınırlarına göre parçalı doğrusal olarak 0-1'e çevirir
    (sınıf sınırları 0.2/0.4/0.6/0.8'e denk gelir; 50+ → 1)."""
    noktalar = [(0, 0.0), (5.2, 0.1), (11.2, 0.25), (21.3, 0.45), (38.0, 0.7), (50.0, 0.85), (70.0, 1.0)]
    if fwi >= 70:
        return 1.0
    for (x0, y0), (x1, y1) in zip(noktalar, noktalar[1:]):
        if fwi <= x1:
            return round(y0 + (y1 - y0) * (fwi - x0) / (x1 - x0), 3)
    return 1.0
