"""AteşKes — Loglama, istek izleme, standart hata yanıtları (Ay 5 · Hafta 17-18, Ay 6 · Hafta 22).

Esma.
* Her isteğe bir `X-Istek-Id` verilir (istemci gönderirse o kullanılır) ve yanıt başlığına
  `X-Isleme-Suresi-Ms` yazılır. Log satırında da aynı kimlik olur → "kullanıcı hata aldı"
  dendiğinde log'da tek aramayla bulunur.
* Endpoint başına süre istatistikleri (p50/p95/maks) bellekte tutulur, `/metrikler` döndürür.
* Bütün hatalar aynı biçimde döner:
      {"hata": {"kod": "...", "mesaj": "...", "detay": ...}, "istek_id": "..."}
  Beklenmeyen hatalarda yığın izi (stack trace) istemciye gönderilmez, yalnızca loglanır.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ayarlar import ayarlar

logger = logging.getLogger("ateskes.istek")


class _JsonBicim(logging.Formatter):
    def format(self, kayit: logging.LogRecord) -> str:
        d = {"zaman": self.formatTime(kayit, "%Y-%m-%dT%H:%M:%S"), "seviye": kayit.levelname,
             "kaynak": kayit.name, "mesaj": kayit.getMessage()}
        for alan in ("istek_id", "yol", "durum", "sure_ms"):
            if hasattr(kayit, alan):
                d[alan] = getattr(kayit, alan)
        if kayit.exc_info:
            d["hata"] = self.formatException(kayit.exc_info)
        return json.dumps(d, ensure_ascii=False)


def loglamayi_kur():
    a = ayarlar()
    kok = logging.getLogger()
    if getattr(kok, "_ateskes_kuruldu", False):
        return
    isleyici = logging.StreamHandler()
    isleyici.setFormatter(_JsonBicim() if a.log_json else
                          logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    kok.handlers = [isleyici]
    kok.setLevel(a.log_seviyesi)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    kok._ateskes_kuruldu = True


# ---------------------------------------------------------------------------
# Süre istatistikleri
# ---------------------------------------------------------------------------
class Metrikler:
    def __init__(self, pencere: int = 500):
        self._kilit = threading.Lock()
        self._sureler = defaultdict(lambda: deque(maxlen=pencere))
        self._sayac = defaultdict(lambda: {"istek": 0, "4xx": 0, "5xx": 0})
        self.baslangic = time.time()

    def kaydet(self, anahtar: str, durum: int, ms: float):
        with self._kilit:
            self._sureler[anahtar].append(ms)
            s = self._sayac[anahtar]
            s["istek"] += 1
            if 400 <= durum < 500:
                s["4xx"] += 1
            elif durum >= 500:
                s["5xx"] += 1

    def ozet(self) -> dict:
        with self._kilit:
            sonuc = {}
            for k, sureler in self._sureler.items():
                s = sorted(sureler)
                q = lambda p: round(s[min(len(s) - 1, int(p * len(s)))], 1)  # noqa: E731
                sonuc[k] = {**self._sayac[k], "p50_ms": q(0.5), "p95_ms": q(0.95), "maks_ms": round(s[-1], 1)}
            return {"calisma_suresi_sn": round(time.time() - self.baslangic), "endpointler": dict(sorted(sonuc.items()))}

    def sifirla(self):
        with self._kilit:
            self._sureler.clear()
            self._sayac.clear()


metrikler = Metrikler()


def hata_govdesi(kod: str, mesaj: str, istek_id: str | None, detay=None) -> dict:
    g = {"hata": {"kod": kod, "mesaj": mesaj}, "istek_id": istek_id}
    if detay is not None:
        g["hata"]["detay"] = detay
    return g


def _istek_id(request: Request) -> str | None:
    return getattr(request.state, "istek_id", None)


def izlemeyi_kur(app: FastAPI):
    @app.middleware("http")
    async def istek_izle(request: Request, call_next):
        istek_id = request.headers.get("X-Istek-Id") or uuid.uuid4().hex[:12]
        request.state.istek_id = istek_id
        t0 = time.perf_counter()
        try:
            yanit = await call_next(request)
        except Exception:  # yakalanmamış hata (exception handler'a ulaşmadan) — güvenli 500
            logger.exception("Yakalanmamış hata [%s] %s", istek_id, request.url.path)
            yanit = JSONResponse(hata_govdesi("SUNUCU_HATASI", "Beklenmeyen bir hata oluştu.", istek_id), 500)
        ms = (time.perf_counter() - t0) * 1000
        rota = request.scope.get("route")
        sablon = getattr(rota, "path", None)
        if sablon is None:
            sablon = "(eşleşmeyen yol)" if yanit.status_code == 404 else request.url.path
        elif request.url.path.startswith("/v1/") and not sablon.startswith("/v1"):
            sablon = "/v1" + sablon  # bu FastAPI sürümü dahil edilen router'ın önekini rotada tutmuyor
        anahtar = f"{request.method} {sablon}"
        metrikler.kaydet(anahtar, yanit.status_code, ms)
        yanit.headers["X-Istek-Id"] = istek_id
        yanit.headers["X-Isleme-Suresi-Ms"] = f"{ms:.1f}"
        seviye = logging.WARNING if yanit.status_code >= 500 or ms > 5000 else logging.INFO
        logger.log(seviye, "%s %s → %d (%.0f ms) [%s]", request.method, request.url.path, yanit.status_code, ms,
                   istek_id, extra={"istek_id": istek_id, "yol": request.url.path,
                                    "durum": yanit.status_code, "sure_ms": round(ms, 1)})
        return yanit

    @app.exception_handler(StarletteHTTPException)
    async def http_hatasi(request: Request, exc: StarletteHTTPException):
        if isinstance(exc.detail, dict) and "kod" in exc.detail:
            kod, mesaj, detay = exc.detail["kod"], exc.detail.get("mesaj", ""), exc.detail.get("detay")
        else:
            kod, mesaj, detay = {400: "GECERSIZ_ISTEK", 404: "BULUNAMADI", 405: "YONTEM_DESTEKLENMIYOR",
                                 409: "CAKISMA", 422: "GECERSIZ_GIRDI", 503: "SERVIS_KULLANILAMIYOR",
                                 502: "DIS_SERVIS_HATASI"}.get(exc.status_code, f"HTTP_{exc.status_code}"), \
                str(exc.detail), None
        return JSONResponse(hata_govdesi(kod, mesaj, _istek_id(request), detay), exc.status_code,
                            headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def dogrulama_hatasi(request: Request, exc: RequestValidationError):
        detay = [{"alan": ".".join(str(p) for p in e.get("loc", []) if p not in ("body", "query")),
                  "mesaj": e.get("msg"), "tur": e.get("type")} for e in exc.errors()]
        return JSONResponse(hata_govdesi("GECERSIZ_GIRDI", "İstek parametreleri geçersiz.", _istek_id(request), detay),
                            422)

    @app.exception_handler(Exception)
    async def genel_hata(request: Request, exc: Exception):
        logger.exception("Beklenmeyen hata [%s] %s", _istek_id(request), request.url.path)
        return JSONResponse(hata_govdesi("SUNUCU_HATASI", "Beklenmeyen bir hata oluştu.", _istek_id(request)), 500)
