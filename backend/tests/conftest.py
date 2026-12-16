"""Backend testleri — internetsiz çalışır (Ay 2 · Hafta 8, Ay 3 · Hafta 11, Ay 4 · Hafta 16).

Bütün dış servis çağrıları `http_istemci.oturum()` üzerinden geçtiği için, testlerde gerçek
`requests.Session` yerine URL'ye göre hazır yanıt veren `SahteOturum` konuyor.

    cd backend
    python -m pytest -q
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Ayarlar import edilmeden ÖNCE: geçici veritabanı, ham kayıt kapalı, ısıtma kapalı
_GECICI = tempfile.mkdtemp(prefix="ateskes_test_")
os.environ.update({
    "DB_YOLU": os.path.join(_GECICI, "test.db"),
    "HAM_KAYIT": "0",
    "ISITMA": "0",
    "MAP_KEY": "GIZLI-TEST-ANAHTARI-123",
    "ORTAM": "test",
    "HTTP_DENEME": "3",
    "YONETICI_ANAHTARI": "",
    "LOG_SEVIYESI": "WARNING",
})

import http_istemci  # noqa: E402
from ayarlar import ayarlari_yenile  # noqa: E402

ayarlari_yenile()
http_istemci.MIN_ARALIK_SN = {k: 0 for k in http_istemci.MIN_ARALIK_SN}  # testte hız sınırı beklemesi yok

# Pilot bölge (Marmaris) içinde 1, dışında 2 yangın — VIIRS CSV biçimi (gerçek FIRMS sütunları)
FIRMS_CSV = (
    "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,"
    "bright_ti5,frp,daynight\n"
    "36.87600,28.23200,340.1,0.4,0.4,2026-08-14,1130,N,VIIRS,h,2.0NRT,300.1,25.4,D\n"
    "37.21530,28.36360,330.5,0.4,0.4,2026-08-14,1042,N,VIIRS,n,2.0NRT,295.0,8.1,D\n"
    "38.40000,27.10000,310.0,0.4,0.4,2026-08-13,2350,N,VIIRS,l,2.0NRT,290.0,1.2,N\n"
)


class SahteYanit:
    def __init__(self, durum=200, govde="", basliklar=None):
        self.status_code = durum
        self._govde = govde
        self.headers = basliklar or {}

    @property
    def text(self):
        return self._govde if isinstance(self._govde, str) else json.dumps(self._govde)

    def json(self):
        return self._govde if not isinstance(self._govde, str) else json.loads(self._govde)


def _meteo(params):
    n = len(str(params["latitude"]).split(","))
    tek = {"current": {"time": "2026-08-14T11:30", "temperature_2m": 37.5, "relative_humidity_2m": 18,
                       "wind_speed_10m": 32.0, "wind_direction_10m": 315}}
    return tek if n == 1 else [tek] * n


def _otd(params):
    konumlar = params["locations"].split("|")
    # merkez yüksek, kuzey alçak → kuzeye bakan yamaç (eğim > 0)
    sonuc = []
    for i, _ in enumerate(konumlar):
        sonuc.append({"elevation": [300.0, 270.0, 330.0, 300.0, 300.0][i % 5]})
    return {"status": "OK", "results": sonuc}


class SahteOturum:
    """URL parçasına göre yanıt verir. `senaryo[anahtar]` bir liste ise sırayla tüketilir
    (ör. önce 503, sonra 200 → retry testi). Değer bir istisna ise fırlatılır."""

    def __init__(self):
        self.cagrilar = []
        self.senaryo = {
            "firms": lambda **k: SahteYanit(200, FIRMS_CSV),
            "open-meteo": lambda params=None, **k: SahteYanit(200, _meteo(params)),
            "opentopodata": lambda params=None, **k: SahteYanit(200, _otd(params)),
            "open-elevation": lambda **k: SahteYanit(503, "kapalı"),
            "overpass": lambda **k: SahteYanit(429, "too many requests"),
        }

    def request(self, yontem, url, params=None, data=None, json=None, timeout=None):
        self.cagrilar.append((yontem, url))
        for anahtar, yanit in self.senaryo.items():
            if anahtar in url:
                if isinstance(yanit, list):
                    yanit = yanit.pop(0) if len(yanit) > 1 else yanit[0]
                if isinstance(yanit, Exception):
                    raise yanit
                if callable(yanit):
                    return yanit(params=params, data=data, json=json)
                return yanit
        raise AssertionError(f"Beklenmeyen dış çağrı: {url}")

    def sayi(self, parca):
        return sum(1 for _, u in self.cagrilar if parca in u)


@pytest.fixture
def sahte(monkeypatch):
    o = SahteOturum()
    monkeypatch.setattr(http_istemci, "oturum", lambda: o)
    monkeypatch.setattr(http_istemci, "_uyu", lambda s: None)  # retry beklemesi yok
    http_istemci.istatistikleri_sifirla()
    # Sultan'ın Overpass ve canlı hava fonksiyonları kendi requests çağrılarını yapıyor → kapat
    import hesaplamalar
    import risk_modeli

    def _overpass_yok(*a, **k):
        raise ConnectionError("test: ağ yok")
    monkeypatch.setattr(hesaplamalar, "osm_kritik_alanlari_cek", _overpass_yok)
    monkeypatch.setattr(risk_modeli, "hava_ve_fwi", _overpass_yok)
    return o


@pytest.fixture
def temiz_db():
    """Her test boş bir veritabanıyla başlar."""
    from ayarlar import ayarlar
    yol = ayarlar().db_yolu
    for ek in ("", "-wal", "-shm"):
        try:
            os.remove(yol + ek)
        except FileNotFoundError:
            pass
        except PermissionError:
            pass
    import veritabani
    veritabani._hazir_yollar.discard(yol)
    conn = veritabani.veritabani_baglan()
    for tablo in ("bolgeler", "yukseklik_onbellek", "kaynak_kayitlari", "kritik_alanlar", "meta_bilgi",
                  "model_sonuclari", "izlenen_rotalar"):
        conn.execute(f"DELETE FROM {tablo}")
    conn.commit()
    conn.close()
    yield yol


@pytest.fixture
def istemci(sahte, temiz_db):
    from fastapi.testclient import TestClient

    import main
    with TestClient(main.app) as c:
        yield c
