"""AteşKes — Dış servis istemcisi (Ay 2 · Hafta 5-6, Ay 5 · Hafta 18).

Esma. FIRMS, Open-Meteo, Open-Topo-Data, Open-Elevation ve Overpass çağrılarının hepsi
buradan geçer. Tek yerde:

  * zaman aşımı (timeout) — hiçbir istek sonsuza kadar beklemez,
  * yeniden deneme (retry) — 429/5xx ve bağlantı hatalarında üstel bekleme ile,
    sunucu `Retry-After` gönderirse ona uyulur,
  * hız sınırı (rate limit) — servis başına iki istek arası en az süre
    (Open-Topo-Data genel API'si: 1 istek/sn),
  * loglama — her çağrının süresi ve sonucu; MAP_KEY loglara yazılmaz,
  * ham kayıt — her kaynağın son ham yanıtı metadata'sıyla `veri/ham/` altına yazılır
    (Hafta 5: "Her kaynağın örnek ham çıktısını sakla; kaynak, zaman, koordinat ve
    veri tipi metadata'sını tut").
  * servis istatistikleri — `/saglik/kaynaklar` ve performans raporu bunları okur.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests

from ayarlar import ayarlar, gizle

logger = logging.getLogger("ateskes.http")

USER_AGENT = "AtesKes/1.0 (+https://github.com/ateskes; orman yangini karar destek)"

# Servis başına iki istek arasındaki en az süre (sn). Genel API kullanım koşullarından.
MIN_ARALIK_SN = {
    "opentopodata": 1.05,
    "open_elevation": 0.5,
    "overpass": 1.0,
    "firms": 0.2,
    "open_meteo": 0.1,
}
TEKRAR_DENENEN_KODLAR = {429, 500, 502, 503, 504}


class KaynakHatasi(Exception):
    """Dış servis kullanılamadığında fırlatılır. `kaynak` hangi servis olduğunu söyler."""

    def __init__(self, kaynak: str, mesaj: str, durum_kodu: int | None = None):
        super().__init__(f"{kaynak}: {mesaj}")
        self.kaynak = kaynak
        self.mesaj = mesaj
        self.durum_kodu = durum_kodu


@dataclass
class ServisIstatistigi:
    istek: int = 0
    basarili: int = 0
    hata: int = 0
    yeniden_deneme: int = 0
    toplam_ms: float = 0.0
    son_basari: str | None = None
    son_hata: str | None = None
    son_hata_mesaji: str | None = None
    sureler: list = field(default_factory=list)  # son 200 başarılı çağrının süresi (ms)

    def sozluk(self) -> dict:
        s = sorted(self.sureler)
        p = (lambda q: round(s[min(len(s) - 1, int(q * len(s)))], 1) if s else None)
        return {
            "istek": self.istek, "basarili": self.basarili, "hata": self.hata,
            "yeniden_deneme": self.yeniden_deneme,
            "ort_ms": round(self.toplam_ms / self.basarili, 1) if self.basarili else None,
            "p50_ms": p(0.5), "p95_ms": p(0.95),
            "son_basari": self.son_basari, "son_hata": self.son_hata, "son_hata_mesaji": self.son_hata_mesaji,
        }


_kilit = threading.Lock()
_uyu = time.sleep  # testlerde beklemesiz sürümle değiştirilir
_son_istek: dict[str, float] = {}
_istatistik: dict[str, ServisIstatistigi] = {}
_oturum: requests.Session | None = None


def _simdi_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def oturum() -> requests.Session:
    global _oturum
    if _oturum is None:
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT})
        _oturum = s
    return _oturum


def istatistikler() -> dict:
    with _kilit:
        return {k: v.sozluk() for k, v in _istatistik.items()}


def istatistikleri_sifirla():
    with _kilit:
        _istatistik.clear()
        _son_istek.clear()


def _hiz_siniri(kaynak: str):
    aralik = MIN_ARALIK_SN.get(kaynak, 0.0)
    if aralik <= 0:
        return
    with _kilit:
        simdi = time.monotonic()
        bekle = _son_istek.get(kaynak, 0.0) + aralik - simdi
        _son_istek[kaynak] = max(simdi, simdi + bekle)
    if bekle > 0:
        _uyu(bekle)


def _ist(kaynak: str) -> ServisIstatistigi:
    if kaynak not in _istatistik:
        _istatistik[kaynak] = ServisIstatistigi()
    return _istatistik[kaynak]


def ham_kaydet(kaynak: str, icerik, metadata: dict):
    """Kaynağın son ham yanıtını (ve metadata'sını) diske yazar. Hata olursa sessizce geçer."""
    a = ayarlar()
    if not a.ham_kayit:
        return
    try:
        klasor = Path(a.ham_kayit_klasoru)
        klasor.mkdir(parents=True, exist_ok=True)
        uzanti = "json" if not isinstance(icerik, str) else "txt"
        veri_yolu = klasor / f"{kaynak}_son.{uzanti}"
        if isinstance(icerik, str):
            veri_yolu.write_text(icerik[:2_000_000], encoding="utf-8")
        else:
            veri_yolu.write_text(json.dumps(icerik, ensure_ascii=False)[:2_000_000], encoding="utf-8")
        meta = {"kaynak": kaynak, "kayit_zamani": _simdi_iso(), "dosya": veri_yolu.name, **metadata}
        (klasor / f"{kaynak}_son.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:  # salt-okunur disk (bazı PaaS) → ham kayıt kapalıymış gibi davran
        logger.debug("Ham kayıt yazılamadı (%s): %s", kaynak, e)


def istek(kaynak: str, yontem: str, url: str, *, params=None, data=None, json_govde=None,
          zaman_asimi: float | None = None, deneme: int | None = None) -> requests.Response:
    """Dayanıklı HTTP isteği. Başarılı (2xx) yanıtı döndürür; olmazsa KaynakHatasi fırlatır."""
    a = ayarlar()
    zaman_asimi = zaman_asimi or a.http_zaman_asimi_sn
    deneme = max(1, deneme or a.http_deneme)
    son_hata = "bilinmeyen hata"
    son_kod = None
    for i in range(deneme):
        _hiz_siniri(kaynak)
        t0 = time.perf_counter()
        with _kilit:
            _ist(kaynak).istek += 1
            if i > 0:
                _ist(kaynak).yeniden_deneme += 1
        try:
            r = oturum().request(yontem, url, params=params, data=data, json=json_govde, timeout=zaman_asimi)
            ms = (time.perf_counter() - t0) * 1000
            if r.status_code < 400:
                with _kilit:
                    st = _ist(kaynak)
                    st.basarili += 1
                    st.toplam_ms += ms
                    st.son_basari = _simdi_iso()
                    st.sureler = (st.sureler + [ms])[-200:]
                logger.info("%s %s → %d (%.0f ms)", kaynak, yontem, r.status_code, ms)
                return r
            son_kod = r.status_code
            son_hata = f"HTTP {r.status_code}: {gizle(r.text[:160])}"
            if r.status_code not in TEKRAR_DENENEN_KODLAR:
                break  # 4xx (ör. hatalı anahtar) tekrar denemekle düzelmez
            bekle = _retry_after(r) or min(2 ** i, 8)
        except requests.exceptions.Timeout:
            son_hata = f"zaman aşımı ({zaman_asimi:.0f} sn)"
            bekle = min(2 ** i, 8)
        except requests.exceptions.RequestException as e:
            son_hata = f"bağlantı hatası: {type(e).__name__}"
            bekle = min(2 ** i, 8)
        logger.warning("%s deneme %d/%d başarısız: %s", kaynak, i + 1, deneme, son_hata)
        if i < deneme - 1:
            _uyu(bekle)
    with _kilit:
        st = _ist(kaynak)
        st.hata += 1
        st.son_hata = _simdi_iso()
        st.son_hata_mesaji = son_hata
    logger.error("%s kullanılamıyor: %s", kaynak, son_hata)
    raise KaynakHatasi(kaynak, son_hata, son_kod)


def _retry_after(r: requests.Response) -> float | None:
    deger = r.headers.get("Retry-After")
    if not deger:
        return None
    try:
        return min(float(deger), 30.0)
    except ValueError:
        return None
