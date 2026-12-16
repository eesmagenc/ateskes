"""NASA FIRMS — aktif yangın noktaları.

Varsayılan kaynak VIIRS (375 m): NOAA-21 + NOAA-20 birlikte. Ay 1'de MODIS_NRT (1 km)
kullanılıyordu; Sultan'ın veri standardı (VERI_STANDARDI.md §5) VIIRS'e geçilmesini önerdi
çünkü MODIS küçük yangınları kaçırıyor ve model VIIRS arşiviyle eğitildi.
16.12.2026 kontrolü (FIRMS /api/data_availability): VIIRS_SNPP_NRT verisi 02.11.2026'da
kesilmiş; NOAA-20 ve NOAA-21 güncel. İki uydu birlikte → günde ~4 geçiş, tekrarlar tekilleştirilir.
`FIRMS_KAYNAK` ortam değişkeniyle (virgüllü liste) değiştirilebilir.

Çıktı standardı (VERI_STANDARDI.md):
  lat/lon 5 ondalık · tespit_zamani UTC ISO 8601 · guven: dusuk | nominal | yuksek
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timezone

from ayarlar import ayarlar
from http_istemci import KaynakHatasi, ham_kaydet, istek

logger = logging.getLogger("ateskes.kaynak.firms")
KAYNAK = "firms"
URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/{kaynak}/{bbox}/{gun}"

_VIIRS_GUVEN = {"l": "dusuk", "low": "dusuk", "n": "nominal", "nominal": "nominal", "h": "yuksek", "high": "yuksek"}


def guven_normalize(deger: str | None) -> str:
    """VIIRS (l/n/h) ve MODIS (0-100) güven değerlerini tek ölçeğe indirger."""
    if deger is None or str(deger).strip() == "":
        return "bilinmiyor"
    d = str(deger).strip().lower()
    if d in _VIIRS_GUVEN:
        return _VIIRS_GUVEN[d]
    try:
        sayi = float(d)
    except ValueError:
        return "bilinmiyor"
    return "dusuk" if sayi < 30 else ("nominal" if sayi < 80 else "yuksek")


def tespit_zamani(acq_date: str, acq_time: str | None) -> str | None:
    """FIRMS acq_date (YYYY-MM-DD) + acq_time (HHMM, UTC) → '2026-08-14T11:30:00Z'."""
    if not acq_date:
        return None
    saat = str(acq_time or "0").strip().zfill(4)
    try:
        d = datetime.strptime(f"{acq_date} {saat}", "%Y-%m-%d %H%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def csv_coz(metin: str, kaynak_adi: str) -> list[dict]:
    """FIRMS CSV metnini standart kayıtlara çevirir. Bozuk satırlar atlanır."""
    metin = (metin or "").strip()
    if not metin or "latitude" not in metin.splitlines()[0]:
        # FIRMS hatalı anahtarda bile 200 + düz metin ("Invalid MAP_KEY") dönebiliyor
        raise KaynakHatasi(KAYNAK, f"beklenmeyen yanıt: {metin[:80]!r}")
    kayitlar, atlanan = [], 0
    for satir in csv.DictReader(io.StringIO(metin)):
        try:
            lat = round(float(satir["latitude"]), 5)
            lon = round(float(satir["longitude"]), 5)
        except (KeyError, TypeError, ValueError):
            atlanan += 1
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            atlanan += 1
            continue
        try:
            frp = float(satir.get("frp") or "nan")
            frp = None if frp != frp else round(frp, 2)
        except ValueError:
            frp = None
        kayitlar.append({
            "lat": lat, "lon": lon,
            "tespit_zamani": tespit_zamani(satir.get("acq_date", ""), satir.get("acq_time")),
            "guven": guven_normalize(satir.get("confidence")),
            "frp": frp,
            "uydu": satir.get("satellite") or None,
            "gunduz_gece": satir.get("daynight") or None,
            # Ay 1 alanları (frontend ve eski istemciler için aynen korunuyor)
            "acq_date": satir.get("acq_date", ""),
            "confidence": satir.get("confidence", ""),
            "kaynak": f"NASA FIRMS {kaynak_adi}",
        })
    if atlanan:
        logger.warning("FIRMS: %d bozuk satır atlandı", atlanan)
    return kayitlar


def tekillestir(kayitlar: list[dict], esik_derece: float = 0.004) -> list[dict]:
    """Aynı yangının farklı uydu/geçişlerdeki tekrar tespitlerini birleştirir (~400 m, VIIRS pikseli 375 m).
    En yeni tespit tutulur; FRP en yüksek değer olarak korunur. Girdi en yeni önce sıralı olmalı."""
    sonuc: list[dict] = []
    izgara: dict[tuple[int, int], list[dict]] = {}
    for k in kayitlar:
        h = (int(k["lat"] / esik_derece), int(k["lon"] / esik_derece))
        komsu = [x for dx in (-1, 0, 1) for dy in (-1, 0, 1) for x in izgara.get((h[0] + dx, h[1] + dy), [])
                 if abs(x["lat"] - k["lat"]) <= esik_derece and abs(x["lon"] - k["lon"]) <= esik_derece]
        if komsu:
            ana = komsu[0]
            if (k.get("frp") or 0) > (ana.get("frp") or 0):
                ana["frp"] = k["frp"]
            ana["tespit_sayisi"] = ana.get("tespit_sayisi", 1) + 1
            continue
        k = {**k, "tespit_sayisi": 1}
        izgara.setdefault(h, []).append(k)
        sonuc.append(k)
    return sonuc


def aktif_yanginlar(bbox: str | None = None, gun: int | None = None, kaynak_adi: str | None = None) -> list[dict]:
    """bbox: 'batı,güney,doğu,kuzey' (FIRMS sırası). gun: 1-10.
    kaynak_adi: virgülle birden çok uydu ürünü (varsayılan FIRMS_KAYNAK). Hepsi sorgulanır, birleştirilir,
    tekrar tespitler tekilleştirilir. Bir ürün hata verirse diğerleriyle devam edilir; hepsi hata verirse
    KaynakHatasi. Döner: standart kayıt listesi, en yeni tespit önce."""
    a = ayarlar()
    if not a.map_key:
        raise KaynakHatasi(KAYNAK, "MAP_KEY tanımlı değil (.env veya ortam değişkeni)")
    bbox = bbox or a.firms_bbox
    gun = max(1, min(int(gun or a.firms_gun), 10))
    urunler = [u.strip() for u in (kaynak_adi or a.firms_kaynak).split(",") if u.strip()]
    tum, hatalar, sayim, ham = [], [], {}, []
    for urun in urunler:
        try:
            r = istek(KAYNAK, "GET", URL.format(key=a.map_key, kaynak=urun, bbox=bbox, gun=gun), zaman_asimi=45)
            k = csv_coz(r.text, urun)
        except KaynakHatasi as e:
            hatalar.append(f"{urun}: {e.mesaj}")
            logger.warning("FIRMS %s alınamadı: %s", urun, e.mesaj)
            continue
        sayim[urun] = len(k)
        tum.extend(k)
        ham.append(r.text)
    if len(hatalar) == len(urunler):
        raise KaynakHatasi(KAYNAK, "; ".join(hatalar))
    tum.sort(key=lambda k: k["tespit_zamani"] or "", reverse=True)
    kayitlar = tekillestir(tum)
    ham_kaydet(KAYNAK, "\n\n".join(ham), {"veri_tipi": "CSV (FIRMS area API)", "uydu_urunleri": sayim,
                                          "hatalar": hatalar, "bbox": bbox, "gun": gun,
                                          "ham_kayit": len(tum), "tekil_kayit": len(kayitlar),
                                          "koordinat_sistemi": "EPSG:4326", "zaman": "UTC (acq_date + acq_time)"})
    return kayitlar
