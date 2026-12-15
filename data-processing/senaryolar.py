"""AteşKes — Pilot senaryolar, duyarlılık analizi ve performans ölçümü.

Sultan — Ay 4 Hafta 14/16, Ay 5 Hafta 18/19.

Çalıştırma (data-processing klasöründen):
    python senaryolar.py              # tüm senaryolar + duyarlılık + performans
    python senaryolar.py yuksek_risk  # tek senaryo

Çıktılar (veri/senaryolar/):
    <id>.geojson   — haritada doğrudan açılabilir (yangın, tahmini çevre, rotalar, kritik alanlar)
    <id>.json      — özet: tahliye listesi, müdahale planı, rota karşılaştırması
    ozet.md        — tüm sonuçların tablosu (rapora girdi)
Tamamen internetsiz çalışır (veri/pilot_marmaris/ snapshot'ı kullanılır).
"""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import replace
from functools import lru_cache

from arazi_ortusu import AraziOrtusu
from dem import DEM
from rota import MaliyetAyarlari, RotaMotoru, rotalari_karsilastir, rotayi_yeniden_degerlendir
from tahliye import mudahale_plani, tahliye_listesi
from yayilim import TehditAlani, YanginNoktasi
from yol_agi import graf_yukle

KLASOR = os.path.dirname(os.path.abspath(__file__))
CIKTI = os.path.join(KLASOR, "veri", "senaryolar")


# ---------------------------------------------------------------------------
# Pilot veri (bir kez yüklenir)
# ---------------------------------------------------------------------------
class PilotVeri:
    def __init__(self, ad="marmaris"):
        k = os.path.join(KLASOR, "veri", f"pilot_{ad}")
        self.dem = DEM.yukle(os.path.join(k, "dem.npz"))
        ay = os.path.join(k, "arazi.npz")
        self.arazi = AraziOrtusu.yukle(ay) if os.path.exists(ay) else None
        self.G = graf_yukle(os.path.join(k, "yol_agi.json.gz"))
        self.motor = RotaMotoru(self.G)
        with open(os.path.join(k, "noktalar.json"), encoding="utf-8") as f:
            self.noktalar = json.load(f)
        with open(os.path.join(k, "meta.json"), encoding="utf-8") as f:
            self.meta = json.load(f)
        self.itfaiyeler = [n for n in self.noktalar if n["tip"] == "itfaiye"]
        self.toplanma = [n for n in self.noktalar if n["tip"] == "toplanma_alani"]

    def yangin(self, lat, lon, **hava) -> YanginNoktasi:
        """Eğim ve yokuş yukarı yön DEM'den otomatik alınır."""
        egim = self.dem.egim_al(lat, lon)
        if self.arazi is not None and "yakit" not in hava:
            hava["yakit"] = round(self.arazi.yakit_orani(lat, lon, 150), 2)
        return YanginNoktasi(lat=lat, lon=lon, egim_derece=round(egim, 1),
                             yukari_yon=round(self.dem.yukari_yon_al(lat, lon)) if egim >= 2 else None, **hava)


@lru_cache(maxsize=1)
def pilot() -> PilotVeri:
    return PilotVeri()


# ---------------------------------------------------------------------------
# Senaryo tanımları (Hafta 19: en az 3 tekrarlanabilir senaryo)
# ---------------------------------------------------------------------------
# Meteorolojik rüzgar yönü = rüzgarın GELDİĞİ yön. Ege'de yaz rüzgarı (meltem/etesian)
# genellikle kuzey-kuzeybatıdan eser.
SENARYOLAR = {
    "dusuk_risk": {
        "baslik": "Düşük risk — sakin hava, şehirden uzak küçük yangın",
        "yanginlar": [dict(lat=36.893, lon=28.305, ruzgar_hizi=8, ruzgar_yonu=200, sicaklik=24, nem=55, ad="Kuzeydoğu sırtları")],
        "beklenen": "Az sayıda kritik alan etkilenir, ACİL kayıt olmaz; müdahale rotası en kısa rotaya yakın.",
    },
    "yuksek_risk": {
        "baslik": "Yüksek risk — sıcak/kuru meltem, rüzgar yangını Armutalan'a doğru itiyor",
        "yanginlar": [dict(lat=36.876, lon=28.232, ruzgar_hizi=35, ruzgar_yonu=315, sicaklik=38, nem=18, ad="Armutalan kuzeybatı yamaçları")],
        "beklenen": "Rüzgar altındaki (GD) oteller, okullar ve hastaneler ACİL/HAZIRLIK listesine girer; "
                    "itfaiye yangına baş (GD) yönünden değil batı/kuzeybatı tarafından yaklaşır; en kısa rota dik yokuş nedeniyle reddedilir.",
    },
    "hizli_yayilim_dik": {
        "baslik": "Hızlı yayılım + dik arazi — rüzgar yokuş yukarı esiyor",
        "yanginlar": [dict(lat=36.828, lon=28.203, ruzgar_hizi=30, ruzgar_yonu=None, sicaklik=36, nem=22, ad="İçmeler batı vadisi")],
        "ruzgar_yokus_yukari": True,  # rüzgar yönü DEM'deki yokuş yukarı yöne göre ayarlanır
        "beklenen": "Yayılma hızı 'hizli'; itfaiye rotası %25'ten dik orman yollarını kullanmaz.",
    },
    "dinamik_ruzgar_donusu": {
        "baslik": "Dinamik — 1 saat sonra rüzgar güneybatıya döner ve sıçrama (spot) yangını çıkar",
        "temel": "yuksek_risk",
        "sonra": {"ruzgar_hizi": 45, "ruzgar_yonu": 225,
                  # Yeni rüzgarın (GB'dan → KD'ya) taşıdığı kıvılcımla ana yangının ~1.5 km KD'sunda
                  "ek_yangin": dict(lat=36.884, lon=28.246, ad="Sıçrama yangını")},
        "beklenen": "Önceki müdahale/tahliye rotaları yeniden değerlendirilir; kesilen/değişen rota nedeniyle raporlanır.",
    },
}


def _yanginlari_kur(p: PilotVeri, tanim) -> list[YanginNoktasi]:
    sonuc = []
    for y in tanim["yanginlar"]:
        y = dict(y)
        if tanim.get("ruzgar_yokus_yukari"):
            yukari = p.dem.yukari_yon_al(y["lat"], y["lon"])
            y["ruzgar_yonu"] = round((yukari + 180) % 360)  # rüzgar aşağıdan yukarı doğru eser
        sonuc.append(p.yangin(**y))
    return sonuc


# ---------------------------------------------------------------------------
# GeoJSON
# ---------------------------------------------------------------------------
def _ozellik(geom, **prop):
    return {"type": "Feature", "geometry": geom, "properties": prop}


def _geojson(yanginlar, tehdit, mudahale, karsilastirma, kayitlar, tahliye_rotalari):
    f = []
    for y in yanginlar:
        f.append(_ozellik({"type": "Point", "coordinates": [y.lon, y.lat]}, katman="yangin", ad=y.ad,
                          risk=y.risk, yayilma_m_sa_bas=round(y.yayilma_hizi(y.bas_yonu())), bas_yonu=y.bas_yonu(),
                          ruzgar_hizi=y.ruzgar_hizi, ruzgar_yonu=y.ruzgar_yonu, egim_derece=y.egim_derece))
    for saat in (1, 3):
        for halka in tehdit.tahmini_cevre(saat):
            f.append(_ozellik({"type": "Polygon", "coordinates": [halka]}, katman="tahmini_cevre", saat=saat))
        for halka in tehdit.tahmini_cevre(saat, carpan=1 + tehdit.belirsizlik):
            f.append(_ozellik({"type": "Polygon", "coordinates": [halka]}, katman="tahmini_cevre_kotu", saat=saat,
                              aciklama="Yangın %35 daha hızlı ilerlerse"))
    if karsilastirma and karsilastirma["en_kisa"].bulundu:
        f.append(karsilastirma["en_kisa"].geojson({"katman": "rota_en_kisa_reddedilen"}))
    if mudahale.get("bulundu"):
        f.append(mudahale["rota"].geojson({"katman": "rota_mudahale", "istasyon": mudahale["istasyon"],
                                          "aciklama_metni": mudahale["aciklama"]}))
    for k in kayitlar:
        f.append(_ozellik({"type": "Point", "coordinates": [k.lon, k.lat]}, katman="kritik_alan", **k.sozluk()))
    for k in kayitlar[:5]:  # en öncelikli 5 alanın tahliye rotası
        r = tahliye_rotalari.get(f"{k.isim}|{k.lat:.5f},{k.lon:.5f}")
        if r is not None and r.bulundu:
            f.append(r.geojson({"katman": "rota_tahliye", "alan": k.isim, "durum": k.durum}))
    return {"type": "FeatureCollection", "features": f}


# ---------------------------------------------------------------------------
# Çalıştırma
# ---------------------------------------------------------------------------
def senaryo_calistir(sid: str, kaydet: bool = True, ayar: MaliyetAyarlari | None = None) -> dict:
    p = pilot()
    tanim = SENARYOLAR[sid]
    if "temel" in tanim:
        return _dinamik_calistir(sid, kaydet)
    t0 = time.perf_counter()
    yanginlar = _yanginlari_kur(p, tanim)
    tehdit = TehditAlani(yanginlar, arazi=p.arazi)
    mudahale = mudahale_plani(p.motor, yanginlar[0], tehdit, p.itfaiyeler, ayar)
    karsilastirma = None
    if mudahale.get("bulundu"):
        bas = mudahale["rota"].koordinatlar[0]
        karsilastirma = rotalari_karsilastir(p.motor, bas, mudahale["hedef"], tehdit, "itfaiye", ayar)
    kayitlar, tahliye_rotalari = tahliye_listesi(p.motor, p.noktalar, tehdit, p.toplanma, ayar=ayar)
    sure = time.perf_counter() - t0

    sayim = {d: sum(1 for k in kayitlar if k.durum == d) for d in ("ACIL", "HAZIRLIK", "IZLE")}
    sonuc = {
        "id": sid, "baslik": tanim["baslik"], "beklenen": tanim["beklenen"],
        "yanginlar": [{"ad": y.ad, "lat": y.lat, "lon": y.lon, "risk": y.risk, "egim_derece": y.egim_derece,
                       "yukari_yon": y.yukari_yon, "ruzgar_hizi": y.ruzgar_hizi, "ruzgar_yonu": y.ruzgar_yonu,
                       "bas_yonu": y.bas_yonu(), "bas_yayilma_m_sa": round(y.yayilma_hizi(y.bas_yonu())),
                       "arka_yayilma_m_sa": round(min(y.yayilma_hizi(b) for b in range(0, 360, 5)))}
                      for y in yanginlar],
        "tahliye_sayim": sayim,
        "tahliye_listesi": [k.sozluk() for k in kayitlar],
        "mudahale": ({k: v for k, v in mudahale.items() if k != "rota"} | {"rota": mudahale["rota"].ozet()})
                    if mudahale.get("bulundu") else mudahale,
        "karsilastirma": ({"onerilen": karsilastirma["onerilen"].ozet(), "en_kisa": karsilastirma["en_kisa"].ozet(),
                           "aciklama": karsilastirma["aciklama"]} if karsilastirma else None),
        "hesap_suresi_sn": round(sure, 2),
    }
    if kaydet:
        os.makedirs(CIKTI, exist_ok=True)
        with open(os.path.join(CIKTI, f"{sid}.json"), "w", encoding="utf-8") as f:
            json.dump(sonuc, f, ensure_ascii=False, indent=1)
        with open(os.path.join(CIKTI, f"{sid}.geojson"), "w", encoding="utf-8") as f:
            json.dump(_geojson(yanginlar, tehdit, mudahale, karsilastirma, kayitlar, tahliye_rotalari), f, ensure_ascii=False)
    sonuc["_nesneler"] = {"yanginlar": yanginlar, "tehdit": tehdit, "mudahale": mudahale, "kayitlar": kayitlar}
    return sonuc


def _dinamik_calistir(sid: str, kaydet: bool) -> dict:
    """Hafta 16: koşullar değişince rotaların yeniden değerlendirilmesi."""
    p = pilot()
    tanim = SENARYOLAR[sid]
    once = senaryo_calistir(tanim["temel"], kaydet=False)
    yanginlar0 = once["_nesneler"]["yanginlar"]
    mud0 = once["_nesneler"]["mudahale"]
    kayit0 = {k.isim + str(k.lat): k for k in once["_nesneler"]["kayitlar"]}

    s = tanim["sonra"]
    yanginlar1 = [replace(y, ruzgar_hizi=s["ruzgar_hizi"], ruzgar_yonu=s["ruzgar_yonu"]) for y in yanginlar0]
    ek = dict(s["ek_yangin"])
    yanginlar1.append(p.yangin(**ek, ruzgar_hizi=s["ruzgar_hizi"], ruzgar_yonu=s["ruzgar_yonu"],
                               sicaklik=yanginlar0[0].sicaklik, nem=yanginlar0[0].nem))
    tehdit1 = TehditAlani(yanginlar1, arazi=p.arazi)

    t0 = time.perf_counter()
    mudahale_degerlendirme = None
    if mud0.get("bulundu"):
        d = rotayi_yeniden_degerlendir(p.motor, mud0["rota"], tehdit1, mud0["hedef"])
        mudahale_degerlendirme = {"durum": d["durum"], "neden": d["neden"], "kesilen_km": d["kesilen_km"],
                                  "yeni_rota": d["yeni"].ozet() if d["yeni"].bulundu else None}
    mudahale1 = mudahale_plani(p.motor, yanginlar1[0], tehdit1, p.itfaiyeler)
    kayitlar1, rotalar1 = tahliye_listesi(p.motor, p.noktalar, tehdit1, p.toplanma)
    sure = time.perf_counter() - t0

    degisimler = []
    for k in kayitlar1:
        eski = kayit0.get(k.isim + str(k.lat))
        if eski is None:
            degisimler.append({"isim": k.isim, "tip": k.tip, "once": "listede yok", "sonra": k.durum})
        elif eski.durum != k.durum:
            degisimler.append({"isim": k.isim, "tip": k.tip, "once": eski.durum, "sonra": k.durum})

    sonuc = {
        "id": sid, "baslik": tanim["baslik"], "beklenen": tanim["beklenen"],
        "once": {"tahliye_sayim": once["tahliye_sayim"], "mudahale": once["mudahale"]},
        "sonra": {
            "ruzgar": {"hiz": s["ruzgar_hizi"], "yon": s["ruzgar_yonu"]},
            "tahliye_sayim": {d: sum(1 for k in kayitlar1 if k.durum == d) for d in ("ACIL", "HAZIRLIK", "IZLE")},
            "eski_mudahale_rotasi": mudahale_degerlendirme,
            "yeni_mudahale_plani": ({k: v for k, v in mudahale1.items() if k != "rota"} | {"rota": mudahale1["rota"].ozet()})
                                   if mudahale1.get("bulundu") else mudahale1,
            "durumu_degisen_alanlar": degisimler,
            "tahliye_listesi": [k.sozluk() for k in kayitlar1],
        },
        "yeniden_hesap_suresi_sn": round(sure, 2),
    }
    if kaydet:
        os.makedirs(CIKTI, exist_ok=True)
        with open(os.path.join(CIKTI, f"{sid}.json"), "w", encoding="utf-8") as f:
            json.dump(sonuc, f, ensure_ascii=False, indent=1)
        with open(os.path.join(CIKTI, f"{sid}.geojson"), "w", encoding="utf-8") as f:
            json.dump(_geojson(yanginlar1, tehdit1, mudahale1, None, kayitlar1, rotalar1), f, ensure_ascii=False)
    return sonuc


# ---------------------------------------------------------------------------
# Hafta 14: Duyarlılık (sensitivity) analizi
# ---------------------------------------------------------------------------
def duyarlilik_analizi(sid: str = "yuksek_risk") -> list[dict]:
    """Ağırlıklar değişince müdahale rotası nasıl değişiyor?"""
    p = pilot()
    yanginlar = _yanginlari_kur(p, SENARYOLAR[sid])
    tehdit = TehditAlani(yanginlar, arazi=p.arazi)
    temel = MaliyetAyarlari()
    denemeler = [("temel", temel)]
    denemeler += [(f"w_tehdit={w}", replace(temel, w_tehdit=w)) for w in (0.0, 2.0, 12.0)]
    denemeler += [(f"w_egim={w}", replace(temel, w_egim=w)) for w in (0.0, 1.5)]
    denemeler += [(f"w_sinir_ustu={w}", replace(temel, w_sinir_ustu=w)) for w in (0.0, 5.0)]
    denemeler += [(f"tehdit_esigi={e}", replace(temel, tehdit_esigi=e)) for e in (0.4, 0.8, 1.01)]
    denemeler += [("egim_siniri=kapali", replace(temel, egim_siniri=False))]
    sonuclar = []
    for ad, ayar in denemeler:
        m = mudahale_plani(p.motor, yanginlar[0], tehdit, p.itfaiyeler, ayar)
        if not m.get("bulundu"):
            sonuclar.append({"deneme": ad, "bulundu": False})
            continue
        r = m["rota"]
        sonuclar.append({"deneme": ad, "bulundu": True, "istasyon": m["istasyon"],
                         "uzunluk_km": round(r.uzunluk_m / 1000, 2), "sure_dk": round(r.sure_dk, 1),
                         "maks_tehdit": round(r.maks_tehdit, 2), "tehditli_m": round(r.tehditli_yol_m),
                         "maks_egim": round(r.maks_egim_yuzde, 1), "dik_yol_m": round(r.dik_yol_m)})
    return sonuclar


# ---------------------------------------------------------------------------
# Hafta 18: Performans
# ---------------------------------------------------------------------------
def performans_olc() -> dict:
    sonuc = {}
    t = time.perf_counter()
    k = os.path.join(KLASOR, "veri", "pilot_marmaris")
    G = graf_yukle(os.path.join(k, "yol_agi.json.gz"))
    sonuc["graf_yukleme_sn"] = round(time.perf_counter() - t, 2)
    t = time.perf_counter()
    motor = RotaMotoru(G)
    sonuc["motor_hazirlama_sn"] = round(time.perf_counter() - t, 2)
    sonuc["dugum"], sonuc["kenar"] = G.number_of_nodes(), G.number_of_edges()

    p = pilot()
    yanginlar = _yanginlari_kur(p, SENARYOLAR["yuksek_risk"])
    ciftler = [((36.8616, 28.2451), (36.886, 28.223)), ((36.8064, 28.2289), (36.8704, 28.2679)),
               ((36.8064, 28.2289), (36.893, 28.305)), ((36.8616, 28.2451), (36.7968, 28.2394))]
    satirlar = []
    for bas, hedef in ciftler:
        for sezgi in (True, False):
            tehdit = TehditAlani(yanginlar, arazi=p.arazi)  # soğuk önbellek: en kötü durum
            r = motor.rota_bul(*bas, *hedef, tehdit, "itfaiye", sezgi_kullan=sezgi)
            satirlar.append({"algoritma": "A*" if sezgi else "Dijkstra", "bulundu": r.bulundu,
                             "uzunluk_km": round(r.uzunluk_m / 1000, 1),
                             "genisletilen": r.genisletilen_dugum, "ms": round(r.hesap_ms), "maliyet": round(r.maliyet, 3)})
    sonuc["rota"] = satirlar
    t = time.perf_counter()
    tahliye_listesi(p.motor, p.noktalar, TehditAlani(yanginlar, arazi=p.arazi), p.toplanma)
    sonuc["tahliye_listesi_sn"] = round(time.perf_counter() - t, 2)
    return sonuc


# ---------------------------------------------------------------------------
def _md_tablo(satirlar, sutunlar):
    s = "| " + " | ".join(sutunlar) + " |\n|" + "---|" * len(sutunlar) + "\n"
    for r in satirlar:
        s += "| " + " | ".join(str(r.get(c, "")) for c in sutunlar) + " |\n"
    return s


def hepsini_calistir():
    os.makedirs(CIKTI, exist_ok=True)
    md = ["# AteşKes — Senaryo sonuçları (otomatik üretildi: `python senaryolar.py`)\n"]
    for sid in SENARYOLAR:
        print(f"→ {sid}")
        s = senaryo_calistir(sid)
        md.append(f"\n## {s['baslik']}  (`{sid}`)\n\n**Beklenen:** {s['beklenen']}\n")
        if "once" in s:
            md.append(f"\n- Önce: {s['once']['tahliye_sayim']}  →  Sonra: {s['sonra']['tahliye_sayim']}\n")
            e = s["sonra"]["eski_mudahale_rotasi"]
            if e:
                md.append(f"- Eski müdahale rotası: **{e['durum']}** — {e['neden']}\n")
            md.append(f"- Durumu değişen alan sayısı: {len(s['sonra']['durumu_degisen_alanlar'])}\n")
            md.append(f"- Yeniden hesaplama süresi: {s['yeniden_hesap_suresi_sn']} sn\n")
            continue
        for y in s["yanginlar"]:
            md.append(f"\n- Yangın: {y['ad']} — risk {y['risk']}, eğim {y['egim_derece']}°, rüzgar {y['ruzgar_hizi']} km/s "
                      f"{y['ruzgar_yonu']}°'den; baş yönü {y['bas_yonu']}° ({y['bas_yayilma_m_sa']} m/sa), "
                      f"arka {y['arka_yayilma_m_sa']} m/sa\n")
        md.append(f"- Tahliye: {s['tahliye_sayim']}\n")
        if s["mudahale"].get("bulundu"):
            md.append(f"- Müdahale: {s['mudahale']['aciklama']}\n")
        if s["karsilastirma"]:
            for a in s["karsilastirma"]["aciklama"]:
                md.append(f"  - {a}\n")
        ilk = [k for k in s["tahliye_listesi"]][:8]
        if ilk:
            md.append("\n" + _md_tablo(ilk, ["sira", "isim", "tip", "durum", "tehdit", "tahliye_skoru",
                                            "yangin_varis_dk", "tahliye_dk", "guvenlik_payi_dk", "guvenlik_payi_kotu_dk"]))
        md.append(f"\nHesap süresi: {s['hesap_suresi_sn']} sn\n")

    print("→ duyarlılık analizi")
    d = duyarlilik_analizi()
    md.append("\n## Duyarlılık analizi (yuksek_risk, müdahale rotası)\n\n")
    md.append(_md_tablo(d, ["deneme", "istasyon", "uzunluk_km", "sure_dk", "maks_tehdit", "tehditli_m", "maks_egim", "dik_yol_m"]))
    print("→ performans")
    pf = performans_olc()
    md.append(f"\n## Performans\n\nGraf: {pf['dugum']} düğüm, {pf['kenar']} kenar. Yükleme {pf['graf_yukleme_sn']} sn, "
              f"motor hazırlama {pf['motor_hazirlama_sn']} sn, tam tahliye listesi {pf['tahliye_listesi_sn']} sn.\n\n")
    md.append(_md_tablo(pf["rota"], ["algoritma", "bulundu", "uzunluk_km", "genisletilen", "ms", "maliyet"]))
    with open(os.path.join(CIKTI, "ozet.md"), "w", encoding="utf-8") as f:
        f.write("".join(md))
    with open(os.path.join(CIKTI, "duyarlilik_performans.json"), "w", encoding="utf-8") as f:
        json.dump({"duyarlilik": d, "performans": pf}, f, ensure_ascii=False, indent=1)
    print("Tamam →", CIKTI)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        s = senaryo_calistir(sys.argv[1])
        s.pop("_nesneler", None)
        print(json.dumps(s, ensure_ascii=False, indent=1)[:4000])
    else:
        hepsini_calistir()
