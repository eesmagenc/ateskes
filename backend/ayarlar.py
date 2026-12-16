"""AteşKes — Ortam değişkenleri ve sabit ayarlar (Ay 5 · Hafta 18, Ay 6 · Hafta 22).

Esma. Bütün yapılandırma TEK yerden okunur; kodun başka hiçbir yerinde
os.getenv() çağrılmaz. Böylece:
  * yerelde `.env`, Render/Railway'de panelden girilen değişkenler aynı şekilde çalışır,
  * gizli anahtarlar (MAP_KEY) koda, loglara ve API yanıtlarına sızmaz,
  * `/saglik` hangi ayarların eksik olduğunu (değerlerini göstermeden) raporlayabilir.

Örnek dosya: repo kökündeki `.env.example`.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_KLASORU = Path(__file__).resolve().parent
PROJE_KOKU = BACKEND_KLASORU.parent
VERI_ISLEME_KLASORU = PROJE_KOKU / "data-processing"
PILOT_KLASORU = VERI_ISLEME_KLASORU / "veri" / "pilot_marmaris"

# Sultan'ın data-processing/ modülleri (hesaplamalar, rota, risk_modeli, ...) düz dosya
# olarak duruyor; backend'in her modülü bunları import edebilsin diye yol bir kez eklenir.
if str(VERI_ISLEME_KLASORU) not in sys.path:
    sys.path.append(str(VERI_ISLEME_KLASORU))

# Önce backend/.env, sonra kök .env (ilk bulunan değer geçerli; ortamdaki değer her zaman önceliklidir)
load_dotenv(BACKEND_KLASORU / ".env")
load_dotenv(PROJE_KOKU / ".env")


def _bool(ad: str, varsayilan: bool) -> bool:
    deger = os.getenv(ad)
    if deger is None or deger.strip() == "":
        return varsayilan
    return deger.strip().lower() in ("1", "true", "evet", "yes", "on")


def _int(ad: str, varsayilan: int) -> int:
    try:
        return int(os.getenv(ad, varsayilan))
    except (TypeError, ValueError):
        return varsayilan


def _float(ad: str, varsayilan: float) -> float:
    try:
        return float(os.getenv(ad, varsayilan))
    except (TypeError, ValueError):
        return varsayilan


def _liste(ad: str, varsayilan: str) -> list[str]:
    return [p.strip() for p in os.getenv(ad, varsayilan).split(",") if p.strip()]


@dataclass(frozen=True)
class Ayarlar:
    # --- Ortam ---
    ortam: str = field(default_factory=lambda: os.getenv("ORTAM", "gelistirme"))  # gelistirme | test | canli
    log_seviyesi: str = field(default_factory=lambda: os.getenv("LOG_SEVIYESI", "INFO").upper())
    log_json: bool = field(default_factory=lambda: _bool("LOG_JSON", False))

    # --- Gizli anahtarlar ---
    map_key: str | None = field(default_factory=lambda: os.getenv("MAP_KEY") or None)
    # POST /pipeline/calistir için (canlıda boşsa endpoint kapalıdır)
    yonetici_anahtari: str | None = field(default_factory=lambda: os.getenv("YONETICI_ANAHTARI") or None)

    # --- Veritabanı ---
    db_yolu: str = field(default_factory=lambda: os.getenv("DB_YOLU", str(BACKEND_KLASORU / "veriler.db")))

    # --- CORS ---
    cors_kokenleri: list[str] = field(default_factory=lambda: _liste("CORS_KOKENLERI", "*"))

    # --- Veri kaynakları ---
    # S-NPP'nin NRT verisi 02.11.2026'da kesildi (FIRMS data_availability); aynı VIIRS cihazlı NOAA-21 + NOAA-20
    firms_kaynak: str = field(default_factory=lambda: os.getenv("FIRMS_KAYNAK", "VIIRS_NOAA21_NRT,VIIRS_NOAA20_NRT"))
    firms_bbox: str = field(default_factory=lambda: os.getenv("FIRMS_BBOX", "26,36,45,42"))  # batı,güney,doğu,kuzey (Türkiye)
    firms_gun: int = field(default_factory=lambda: _int("FIRMS_GUN", 1))
    yukseklik_birincil: str = field(default_factory=lambda: os.getenv(
        "YUKSEKLIK_URL", "https://api.opentopodata.org/v1/srtm30m"))
    yukseklik_yedek: str = field(default_factory=lambda: os.getenv(
        "YUKSEKLIK_YEDEK_URL", "https://api.open-elevation.com/api/v1/lookup"))
    meteo_url: str = field(default_factory=lambda: os.getenv("METEO_URL", "https://api.open-meteo.com/v1/forecast"))
    overpass_url: str = field(default_factory=lambda: os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter"))

    # --- HTTP davranışı (Hafta 6 / Hafta 18) ---
    http_zaman_asimi_sn: float = field(default_factory=lambda: _float("HTTP_ZAMAN_ASIMI_SN", 15.0))
    http_deneme: int = field(default_factory=lambda: _int("HTTP_DENEME", 3))
    ham_kayit: bool = field(default_factory=lambda: _bool("HAM_KAYIT", True))  # dış servis ham yanıtlarını sakla
    ham_kayit_klasoru: str = field(default_factory=lambda: os.getenv(
        "HAM_KAYIT_KLASORU", str(BACKEND_KLASORU / "veri" / "ham")))

    # --- Önbellek süreleri ---
    bolge_tazelik_dk: int = field(default_factory=lambda: _int("BOLGE_TAZELIK_DK", 30))
    kritik_alan_tazelik_saat: int = field(default_factory=lambda: _int("KRITIK_ALAN_TAZELIK_SAAT", 24 * 7))

    # --- Yedekler (Hafta 19 / 24) ---
    ornek_veri_yedegi: bool = field(default_factory=lambda: _bool("ORNEK_VERI_YEDEGI", True))
    isitma: bool = field(default_factory=lambda: _bool("ISITMA", True))  # başlangıçta model/graf ön yükleme
    bolge_limit_tavani: int = field(default_factory=lambda: _int("BOLGE_LIMIT_TAVANI", 200))

    @property
    def canli_mi(self) -> bool:
        return self.ortam == "canli"

    def eksikler(self) -> list[str]:
        """Değeri girilmemiş ama gereken ayarlar (değerler asla döndürülmez)."""
        eksik = []
        if not self.map_key:
            eksik.append("MAP_KEY (NASA FIRMS) — yoksa /bolgeler önbellek/örnek veriyle çalışır")
        if self.canli_mi and self.cors_kokenleri == ["*"]:
            eksik.append("CORS_KOKENLERI — canlıda frontend adresiyle sınırlandırılmalı")
        return eksik


_ayarlar: Ayarlar | None = None


def ayarlar() -> Ayarlar:
    global _ayarlar
    if _ayarlar is None:
        _ayarlar = Ayarlar()
    return _ayarlar


def ayarlari_yenile() -> Ayarlar:
    """Testlerde ortam değişkeni değiştirildikten sonra çağrılır."""
    global _ayarlar
    _ayarlar = Ayarlar()
    return _ayarlar


def gizle(metin: str) -> str:
    """Metindeki gizli anahtarı maskeler (log ve hata mesajları için)."""
    a = ayarlar()
    for anahtar in (a.map_key, a.yonetici_anahtari):
        if anahtar and metin:
            metin = metin.replace(anahtar, "***")
    return metin
