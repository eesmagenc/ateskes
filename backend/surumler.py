"""AteşKes — API, model ve veri sürümleri (Ay 3 · Hafta 9/11, Ay 4 · Hafta 15, Ay 6 · Hafta 21).

* API_SURUMU: API sözleşmesinin sürümü (anlamsal sürümleme). Ay 6 · Hafta 21'de
  sözleşme donduruldu: 1.x içinde alan silinmez/yeniden adlandırılmaz, yalnızca eklenir.
* model_bilgisi(): Sultan'ın `modeller/risk_model_v1.json` kartından ad + oluşturma zamanı.
* veri_surumu(): pilot veri kopyası + model + API sürümünden türetilen kısa özet (hash).
  Rota, tahliye ve model yanıtları aynı `veri_surumu`nu taşır → istemci iki yanıtın aynı
  veriyle üretildiğini doğrulayabilir (Hafta 15: "Rota ve tahliye skorlarının aynı veri
  sürümünü kullanmasını sağla").
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache

from ayarlar import PILOT_KLASORU, VERI_ISLEME_KLASORU

API_SURUMU = "1.0.0"
API_SOZLESME = "v1"
MODEL_KARTI_YOLU = VERI_ISLEME_KLASORU / "modeller" / "risk_model_v1.json"


@lru_cache(maxsize=1)
def model_bilgisi() -> dict:
    if not MODEL_KARTI_YOLU.exists():
        return {"model_surumu": None, "model_olusturma": None, "algoritma": None, "durum": "model yok"}
    with open(MODEL_KARTI_YOLU, encoding="utf-8") as f:
        k = json.load(f)
    return {"model_surumu": k.get("model"), "model_olusturma": k.get("olusturma"),
            "algoritma": k.get("algoritma"), "durum": "hazir"}


@lru_cache(maxsize=1)
def pilot_bilgisi() -> dict:
    yol = PILOT_KLASORU / "meta.json"
    if not yol.exists():
        return {"pilot": None}
    with open(yol, encoding="utf-8") as f:
        m = json.load(f)
    return {"pilot": m.get("ad"), "pilot_indirme": m.get("indirme_zamani"), "bbox": m.get("bbox")}


@lru_cache(maxsize=1)
def veri_surumu() -> str:
    m, p = model_bilgisi(), pilot_bilgisi()
    ham = f"{API_SURUMU}|{m.get('model_surumu')}|{m.get('model_olusturma')}|{p.get('pilot')}|{p.get('pilot_indirme')}"
    return "vs-" + hashlib.sha1(ham.encode()).hexdigest()[:10]


def surum_ozeti() -> dict:
    return {"api_surumu": API_SURUMU, "api_sozlesme": API_SOZLESME, "veri_surumu": veri_surumu(),
            **model_bilgisi(), **pilot_bilgisi()}
