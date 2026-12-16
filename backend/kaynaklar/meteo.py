"""Open-Meteo — anlık hava (sıcaklık, nem, rüzgar hızı/yönü).

Ay 1'de her nokta için ayrı istek atılıyordu (20 nokta = 20 istek). Open-Meteo tek istekte
virgülle ayrılmış çok sayıda koordinatı kabul ediyor; burada 50'lik gruplarla toplu istek
atılıyor (Ay 5 · Hafta 18 optimizasyonu). Anahtar gerekmez.

Birimler (VERI_STANDARDI.md §3): °C, %, km/s, derece (rüzgarın GELDİĞİ yön).
"""
from __future__ import annotations

from ayarlar import ayarlar
from http_istemci import KaynakHatasi, ham_kaydet, istek

KAYNAK = "open_meteo"
GRUP = 50
_ALANLAR = "temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m"


def _donustur(c: dict) -> dict:
    zaman = c.get("time")
    return {
        "sicaklik": c.get("temperature_2m"),
        "nem": c.get("relative_humidity_2m"),
        "ruzgar_hizi": c.get("wind_speed_10m"),
        "ruzgar_yonu": c.get("wind_direction_10m"),
        "olcum_zamani": f"{zaman}:00Z" if zaman and len(zaman) == 16 else zaman,
    }


def hava_toplu(noktalar: list[tuple[float, float]]) -> list[dict | None]:
    """Her nokta için hava sözlüğü (aynı sırayla). Bir grup başarısız olursa o gruptakiler None.
    Hiçbir grup alınamazsa KaynakHatasi."""
    sonuc: list[dict | None] = [None] * len(noktalar)
    son_hata = None
    for bas in range(0, len(noktalar), GRUP):
        grup = noktalar[bas:bas + GRUP]
        params = {
            "latitude": ",".join(f"{lat:.4f}" for lat, _ in grup),
            "longitude": ",".join(f"{lon:.4f}" for _, lon in grup),
            "current": _ALANLAR,
            "wind_speed_unit": "kmh",
            "timezone": "GMT",
        }
        try:
            r = istek(KAYNAK, "GET", ayarlar().meteo_url, params=params)
            veri = r.json()
        except KaynakHatasi as e:
            son_hata = e
            continue
        except ValueError:
            son_hata = KaynakHatasi(KAYNAK, "JSON çözülemedi")
            continue
        liste = veri if isinstance(veri, list) else [veri]
        for i, v in enumerate(liste[:len(grup)]):
            if isinstance(v, dict) and "current" in v:
                sonuc[bas + i] = _donustur(v["current"])
        if bas == 0:
            ham_kaydet(KAYNAK, liste[:3], {"veri_tipi": "JSON (forecast/current)", "nokta_sayisi": len(grup),
                                           "birimler": {"sicaklik": "°C", "nem": "%", "ruzgar": "km/s",
                                                        "ruzgar_yonu": "derece, geldiği yön"},
                                           "zaman": "UTC"})
    if son_hata is not None and all(s is None for s in sonuc):
        raise son_hata
    return sonuc


def hava_verisi_cek(lat: float, lon: float) -> dict | None:
    """Tek nokta (Ay 1 imzası). Servis yoksa None."""
    try:
        return hava_toplu([(lat, lon)])[0]
    except KaynakHatasi:
        return None
