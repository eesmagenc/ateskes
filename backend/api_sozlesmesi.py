"""AteşKes — API sözleşmesini dondurma ve kontrol (Ay 6 · Hafta 21, Esma).

`api_sozlesmesi_v1.json`, v1 sözleşmesinin donmuş özetidir: her endpoint, parametreleri
(zorunlu mu) ve 200 yanıtındaki üst düzey alanlar. Kural: v1 içinde bu dosyadaki hiçbir
şey SİLİNEMEZ veya ZORUNLU hale getirilemez; yalnızca yeni endpoint/alan/isteğe bağlı parametre
eklenebilir. `tests/test_sozlesme.py` her test çalıştırmasında bunu denetler.

    python api_sozlesmesi.py           # mevcut API'yi donmuş sözleşmeyle karşılaştır
    python api_sozlesmesi.py --yaz     # sözleşmeyi yeniden dondur (yalnızca bilinçli sürüm değişikliğinde!)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

KLASOR = Path(__file__).resolve().parent
DOSYA = KLASOR / "api_sozlesmesi_v1.json"


def _sema_cozumle(sema: dict, bilesenler: dict) -> dict:
    if "$ref" in sema:
        return bilesenler[sema["$ref"].split("/")[-1]]
    return sema


def ozet_cikar(openapi: dict) -> dict:
    bilesenler = openapi.get("components", {}).get("schemas", {})
    yollar = {}
    for yol, yontemler in sorted(openapi["paths"].items()):
        for yontem, op in sorted(yontemler.items()):
            parametreler = {p["name"]: bool(p.get("required")) for p in op.get("parameters", [])}
            govde = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
            if govde:
                g = _sema_cozumle(govde, bilesenler)
                zorunlu = set(g.get("required", []))
                parametreler.update({f"govde.{a}": a in zorunlu for a in g.get("properties", {})})
            alanlar = []
            for kod in ("200", "201"):
                sema = op.get("responses", {}).get(kod, {}).get("content", {}).get("application/json", {}).get("schema")
                if sema:
                    alanlar = sorted(_sema_cozumle(sema, bilesenler).get("properties", {}))
            yollar[f"{yontem.upper()} {yol}"] = {"parametreler": dict(sorted(parametreler.items())),
                                                 "yanit_alanlari": alanlar}
    return {"api_surumu": openapi["info"]["version"], "endpointler": yollar}


def guncel_ozet() -> dict:
    os.environ.setdefault("ISITMA", "0")
    sys.path.insert(0, str(KLASOR))
    import main
    return ozet_cikar(main.app.openapi())


def karsilastir(donmus: dict, guncel: dict) -> tuple[list[str], list[str]]:
    """Döner: (kırıcı değişiklikler, eklemeler)"""
    kirici, ek = [], []
    for ep, d in donmus["endpointler"].items():
        g = guncel["endpointler"].get(ep)
        if g is None:
            kirici.append(f"endpoint silindi: {ep}")
            continue
        for p, zorunlu in d["parametreler"].items():
            if p not in g["parametreler"]:
                kirici.append(f"{ep}: parametre silindi: {p}")
            elif g["parametreler"][p] and not zorunlu:
                kirici.append(f"{ep}: isteğe bağlı parametre zorunlu yapıldı: {p}")
        for p, zorunlu in g["parametreler"].items():
            if p not in d["parametreler"] and zorunlu:
                kirici.append(f"{ep}: yeni ZORUNLU parametre: {p}")
            elif p not in d["parametreler"]:
                ek.append(f"{ep}: yeni parametre: {p}")
        for a in d["yanit_alanlari"]:
            if a not in g["yanit_alanlari"]:
                kirici.append(f"{ep}: yanıt alanı silindi: {a}")
    for ep in guncel["endpointler"]:
        if ep not in donmus["endpointler"]:
            ek.append(f"yeni endpoint: {ep}")
    return kirici, ek


def main():
    guncel = guncel_ozet()
    if "--yaz" in sys.argv:
        DOSYA.write_text(json.dumps(guncel, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Sözleşme donduruldu: {DOSYA.name} ({len(guncel['endpointler'])} endpoint)")
        return
    donmus = json.loads(DOSYA.read_text(encoding="utf-8"))
    kirici, ek = karsilastir(donmus, guncel)
    for x in ek:
        print("  +", x)
    for x in kirici:
        print("  !", x)
    print(f"{len(kirici)} kırıcı değişiklik, {len(ek)} ekleme.")
    raise SystemExit(1 if kirici else 0)


if __name__ == "__main__":
    main()
