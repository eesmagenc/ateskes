"""Ay 6 · Hafta 21 — API sözleşmesi donduruldu: v1'de kırıcı değişiklik yapılamaz."""
import json

import api_sozlesmesi


def test_v1_sozlesmesi_kirilmadi(istemci):
    donmus = json.loads(api_sozlesmesi.DOSYA.read_text(encoding="utf-8"))
    guncel = api_sozlesmesi.ozet_cikar(istemci.get("/openapi.json").json())
    kirici, _ = api_sozlesmesi.karsilastir(donmus, guncel)
    assert not kirici, "API v1 sözleşmesi kırıldı:\n" + "\n".join(kirici)


def test_karsilastirma_kirici_degisikligi_yakalar():
    donmus = {"endpointler": {"GET /v1/a": {"parametreler": {"x": False}, "yanit_alanlari": ["veri"]}}}
    guncel = {"endpointler": {"GET /v1/a": {"parametreler": {"x": True, "y": True}, "yanit_alanlari": []}}}
    kirici, _ = api_sozlesmesi.karsilastir(donmus, guncel)
    assert len(kirici) == 3
