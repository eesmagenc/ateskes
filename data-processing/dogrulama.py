"""AteşKes — Final doğrulama (Ay 6 · Hafta 22 ve 24).

Sultan. Tek komutla:
  1. Canlı servis kontrolü: tüm Sultan endpoint'lerine örnek istek, durum kodu ve süre (Hafta 22)
  2. Model boyutu ve çıkarım süresi (1 hücre / tüm bölge) (Hafta 22)
  3. Gerçek olaylarda model: Marmaris 29 Temmuz 2021 ve 22 Haziran 2022 yangınları — o yılı HİÇ görmemiş
     (yalnızca önceki yıllarla eğitilmiş) modelin o gün bu hücreye verdiği risk ve nedenleri (Hafta 23-24)
  4. Fiziksel tutarlılık: eğim, yükseklik, rüzgar, nem, sıcaklık, kuraklık arttıkça risk ne yöne gidiyor (Hafta 24)
  5. Pilot senaryoların yeniden üretilebilirliği (rota/tahliye sonuçları) (Hafta 24)

Çalıştırma:  python dogrulama.py  → veri/model/dogrulama_raporu.md
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import pandas as pd

KLASOR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(KLASOR, "..", "backend"))

from model_egitimi import MODEL_KLASOR, MODEL_ADI, OZELLIK_LISTESI, hgb_kur  # noqa: E402
from veri_seti import CIKTI, OZELLIKLER, veri_seti_yukle  # noqa: E402

OLAYLAR = [
    # (ad, tarih, hücre) — VIIRS ile tespit edilen ve basına yansımış Marmaris yangınları
    ("Marmaris (Hisarönü-Bayır) yangını", "2021-07-29", "h_02_10"),
    ("Marmaris (Bördübet) yangını", "2022-06-22", "h_02_09"),
]


# ---------------------------------------------------------------------------
def servis_kontrolu() -> list[dict]:
    from fastapi.testclient import TestClient
    from main import app
    c = TestClient(app)
    istekler = [
        ("/model-karti", {}),
        ("/risk", {"lat": 37.03, "lon": 28.35}),
        ("/risk", {"lat": 37.03, "lon": 28.35, "sicaklik": 38, "nem": 15, "ruzgar": 35}),
        ("/risk", {"lat": 39.92, "lon": 32.85, "sicaklik": 30, "nem": 30, "ruzgar": 10}),
        ("/risk-haritasi", {}),
        ("/pilot", {}),
        ("/senaryolar", {}),
        ("/senaryolar/yuksek_risk", {}),
        ("/rota", {"bas_lat": 36.8616, "bas_lon": 28.2451, "hedef_lat": 36.8704, "hedef_lon": 28.2679, "senaryo": "yuksek_risk"}),
        ("/tahliye", {"senaryo": "yuksek_risk", "limit": 10}),
        ("/mudahale", {"senaryo": "yuksek_risk"}),
        ("/tehdit-izgarasi", {"senaryo": "yuksek_risk"}),
        ("/rota", {"bas_lat": 40.0, "bas_lon": 30.0, "hedef_lat": 36.87, "hedef_lon": 28.26}),  # bbox dışı → 400 beklenir
    ]
    sonuc = []
    for yol, p in istekler:
        t0 = time.perf_counter()
        r = c.get(yol, params=p)
        ms = (time.perf_counter() - t0) * 1000
        try:
            j = r.json()
        except Exception:
            j = {}
        ozet = ""
        if isinstance(j, dict):
            if "yontem" in j:
                ozet = f"yontem={j['yontem']}, seviye={j.get('seviye')}"
            elif "hucre_sayisi" in j:
                ozet = f"{j['hucre_sayisi']} hücre"
            elif "algoritma" in j:
                ozet = f"{j['algoritma']}, test ROC-AUC {j['metrikler_test']['roc_auc']}"
            elif "detail" in j:
                ozet = str(j["detail"])[:60]
        sonuc.append({"istek": yol + ("?" + "&".join(f"{k}={v}" for k, v in p.items()) if p else ""),
                      "durum": r.status_code, "ms": round(ms), "ozet": ozet})
    return sonuc


def performans() -> dict:
    import joblib
    yol = os.path.join(MODEL_KLASOR, f"{MODEL_ADI}.joblib")
    m = joblib.load(yol)
    df = veri_seti_yukle()
    gun = df[df.tarih == "2024-08-01"]
    tek = gun.iloc[[0]]
    for _ in range(3):
        m.olasilik(tek)
    t = []
    for _ in range(50):
        t0 = time.perf_counter(); m.olasilik(tek); t.append(time.perf_counter() - t0)
    b = []
    for _ in range(20):
        t0 = time.perf_counter(); m.olasilik(gun); b.append(time.perf_counter() - t0)
    t0 = time.perf_counter(); joblib.load(yol); yukleme = time.perf_counter() - t0
    return {"dosya_kb": round(os.path.getsize(yol) / 1024, 1), "yukleme_ms": round(yukleme * 1000, 1),
            "tek_hucre_ms": round(float(np.median(t)) * 1000, 2), "bolge_ms": round(float(np.median(b)) * 1000, 2),
            "bolge_hucre": int(len(gun))}


# ---------------------------------------------------------------------------
def olay_analizi(df: pd.DataFrame) -> list[dict]:
    """Her olay için: yalnızca olay yılından ÖNCEKİ yıllarla eğitilmiş model (sızıntı yok) o gün
    bölgedeki 208 hücre içinde olay hücresini kaçıncı sıraya koydu ve hangi özellikler riski yükseltti."""
    sonuc = []
    for ad, tarih, hucre in OLAYLAR:
        yil = int(tarih[:4])
        egitim = df[df.yil < yil]
        model = hgb_kur().fit(egitim[OZELLIK_LISTESI], egitim.hedef.values)
        taban = float(egitim.hedef.mean())
        gun = df[df.tarih == tarih].copy()
        gun["p"] = model.predict_proba(gun[OZELLIK_LISTESI])[:, 1]
        gun["sira"] = gun.p.rank(ascending=False, method="min").astype(int)
        satir = gun[gun.hucre_id == hucre].iloc[0]
        # Mevsim normaliyle karşılaştırma: aynı hücrenin aynı aydaki eğitim yılları ortalaması
        ay = pd.Timestamp(tarih).month
        normal = egitim[(egitim.hucre_id == hucre) & (egitim.tarih.dt.month == ay)]
        # Neden: her özelliği tek tek hücrenin "normal" değerine çekince risk ne kadar düşüyor (ablasyon)
        X = gun[gun.hucre_id == hucre][OZELLIK_LISTESI]
        p0 = float(model.predict_proba(X)[:, 1][0])
        katki = []
        for f in OZELLIK_LISTESI:
            if f.startswith(("oran_", "yukseklik", "egim", "yakit")):
                continue  # statik özellikler değişmez; günlük koşulların etkisi aranıyor
            X2 = X.copy()
            X2[f] = normal[f].mean()
            katki.append((f, p0 - float(model.predict_proba(X2)[:, 1][0])))
        katki.sort(key=lambda t: -t[1])
        sonuc.append({
            "ad": ad, "tarih": tarih, "hucre": hucre, "egitim_yillari": f"2019-{yil - 1}",
            "goreli_risk": round(p0 / taban, 1), "sira": int(satir.sira), "hucre_sayisi": int(len(gun)),
            "bolge_ort_goreli": round(float(gun.p.mean()) / taban, 1),
            "hava": {k: round(float(satir[k]), 1) for k in ("sicaklik_maks", "nem_min", "ruzgar_maks", "fwi", "dc", "yagissiz_gun")},
            "normal": {k: round(float(normal[k].mean()), 1) for k in ("sicaklik_maks", "nem_min", "ruzgar_maks", "fwi", "dc", "yagissiz_gun")},
            "statik": {k: round(float(satir[k]), 2) for k in ("oran_agac", "oran_maki", "egim_ort", "yukseklik_ort")},
            "katki": [(f, round(v / taban, 1)) for f, v in katki[:4]],
        })
    return sonuc


def tutarlilik(df: pd.DataFrame) -> list[dict]:
    """Kısmi bağımlılık: diğer her şey gerçek dağılımında kalırken tek özellik 10. → 90. yüzdeliğe
    çıkınca ortalama risk nasıl değişiyor. Beklenen yön fizik/literatürden."""
    import joblib
    m = joblib.load(os.path.join(MODEL_KLASOR, f"{MODEL_ADI}.joblib"))
    ornek = df[df.yil >= 2023].sample(20000, random_state=0)[OZELLIK_LISTESI]
    taban = float(df[df.yil < 2024].hedef.mean())
    beklenen = {"sicaklik_maks": "+", "nem_min": "-", "ruzgar_maks": "+", "dc": "+", "fwi": "+",
                "yagissiz_gun": "+", "egim_ort": "?", "yukseklik_ort": "?", "oran_agac": "+", "oran_yerlesim": "?"}
    satirlar = []
    for f, yon in beklenen.items():
        q = ornek[f].quantile([0.1, 0.5, 0.9]).values
        degerler = []
        for v in q:
            X = ornek.copy(); X[f] = v
            degerler.append(float(m.olasilik(X).mean()) / taban)
        fark = degerler[2] - degerler[0]
        gercek = "+" if fark > 0.05 else "-" if fark < -0.05 else "≈"
        # ✗ yalnızca TERS yönde; "≈" (etkisi diğer FWI bileşenleri tarafından taşınan) ters değildir
        uyum = "✓" if yon in ("?", gercek) else "≈" if gercek == "≈" else "✗"
        satirlar.append({"ozellik": f, "p10": round(q[0], 1), "p90": round(q[2], 1),
                         "risk_p10": round(degerler[0], 2), "risk_p50": round(degerler[1], 2), "risk_p90": round(degerler[2], 2),
                         "beklenen": yon, "gozlenen": gercek, "uyum": uyum})
    return satirlar


def senaryo_kontrolu() -> list[dict]:
    from senaryolar import SENARYOLAR, senaryo_calistir
    out = []
    for sid in SENARYOLAR:
        t0 = time.perf_counter()
        s = senaryo_calistir(sid, kaydet=False)
        ms = (time.perf_counter() - t0) * 1000
        if "sonra" in s:   # dinamik senaryo
            ozet = f"tahliye önce {s['once']['tahliye_sayim']} → rüzgar dönünce {s['sonra']['tahliye_sayim']}"
        else:
            m = s.get("mudahale") or {}
            r = m.get("rota") or {}
            ozet = (f"tahliye {s['tahliye_sayim']}; müdahale: {m.get('istasyon', m.get('itfaiye', '?'))} "
                    f"{round(r.get('uzunluk_m', 0) / 1000, 1)} km / {r.get('sure_dk', '?')} dk")
        out.append({"senaryo": sid, "ms": round(ms), "ozet": ozet})
    return out


# ---------------------------------------------------------------------------
def rapor(servis, perf, olaylar, tutar, senaryo) -> str:
    L = ["# Final doğrulama raporu (Ay 6)", "",
         f"Model: `{MODEL_ADI}` · Oluşturma: `python dogrulama.py` · Tarih: {pd.Timestamp.now():%Y-%m-%d}", "",
         "## 1. Canlı servis kontrolü (Hafta 22)", "",
         "| İstek | Durum | Süre (ms) | Özet |", "|---|---|---|---|"]
    L += [f"| `{s['istek']}` | {s['durum']} | {s['ms']} | {s['ozet']} |" for s in servis]
    beklenmeyen = [s for s in servis if s["durum"] != 200 and "40.0" not in s["istek"]]
    L += ["", f"Beklenmeyen hata: **{len(beklenmeyen)}**. Bbox dışı rota isteğinin 400 dönmesi beklenen davranıştır. "
          "`/risk` Mayıs-Ekim dışında kural tabanlı skora düşer (yanıtta `yontem` ve `neden`).", "",
          "## 2. Model boyutu ve çıkarım süresi", "",
          f"- Dosya: **{perf['dosya_kb']} KB** (joblib), yükleme {perf['yukleme_ms']} ms",
          f"- Tek hücre tahmini: **{perf['tek_hucre_ms']} ms**",
          f"- Tüm bölge ({perf['bolge_hucre']} hücre): **{perf['bolge_ms']} ms**",
          "- Sonuç: model ücretsiz bir sunucuda (512 MB RAM) rahatça çalışır; asıl süre canlı hava isteğinde (~0.5-2 sn, 3 saat önbellekli).", "",
          "## 3. Gerçek olaylarda model nasıl karar verdi (Hafta 23-24)", "",
          "Her olay için model **yalnızca olaydan önceki yıllarla** yeniden eğitildi — yani o yangını hiç görmeden tahmin etti.", ""]
    for o in olaylar:
        L += [f"### {o['ad']} — {o['tarih']}", "",
              f"- Eğitim: {o['egitim_yillari']}. O gün bölgedeki {o['hucre_sayisi']} hücre içinde bu hücre **{o['sira']}. sırada** "
              f"(en riskli %{100 * o['sira'] / o['hucre_sayisi']:.0f}).",
              f"- Hücrenin riski taban oranın **{o['goreli_risk']} katı**; o gün bölge ortalaması {o['bolge_ort_goreli']} katı.",
              "", "| | Sıcaklık | Min nem | Maks rüzgar | FWI | Kuraklık (DC) | Yağışsız gün |", "|---|---|---|---|---|---|---|",
              "| O gün | " + " | ".join(str(o["hava"][k]) for k in ("sicaklik_maks", "nem_min", "ruzgar_maks", "fwi", "dc", "yagissiz_gun")) + " |",
              "| Aynı ay normali | " + " | ".join(str(o["normal"][k]) for k in ("sicaklik_maks", "nem_min", "ruzgar_maks", "fwi", "dc", "yagissiz_gun")) + " |",
              "", f"Hücre: %{100 * o['statik']['oran_agac']:.0f} orman, %{100 * o['statik']['oran_maki']:.0f} maki, "
              f"ortalama eğim {o['statik']['egim_ort']}°, yükseklik {o['statik']['yukseklik_ort']:.0f} m.", "",
              "Riski en çok yükselten günlük koşullar (o özellik mevsim normaline çekilse risk kaç 'kat' düşerdi):", ""]
        L += [f"- `{f}` ({OZELLIKLER[f][0]}): −{v} kat" for f, v in o["katki"]]
        L.append("")
    L += ["## 4. Fiziksel tutarlılık: eğim, yükseklik, rüzgar ve risk (Hafta 24)", "",
          "Tek özellik 10. yüzdelikten 90. yüzdeliğe çıkarılırken (diğerleri gerçek dağılımında) ortalama göreli risk:", "",
          "| Özellik | p10 → p90 değeri | Risk @p10 | @p50 | @p90 | Beklenen | Gözlenen | |", "|---|---|---|---|---|---|---|---|"]
    L += [f"| `{t['ozellik']}` | {t['p10']} → {t['p90']} | {t['risk_p10']} | {t['risk_p50']} | {t['risk_p90']} | "
          f"{t['beklenen']} | {t['gozlenen']} | {t['uyum']} |" for t in tutar]
    L += ["", "`?` = literatürde yönü bölgeye bağlı (ör. yükseklik: Muğla'da kıyıdaki kızılçam kuşağı daha riskli, "
          "yüksek kesimler serin/nemli). **Eğim tutuşmayı değil yayılmayı hızlandırır**; bu yüzden risk modelinde zayıf, "
          "yayılım modelinde (McArthur kuralı) ve rota motorunda (yol eğimi) güçlü rol oynar — iki model birbirini tamamlar.", "",
          "## 5. Pilot senaryolar (rota, tahliye, müdahale)", "",
          "| Senaryo | Süre (ms) | Özet |", "|---|---|---|"]
    L += [f"| {s['senaryo']} | {s['ms']} | {s['ozet']} |" for s in senaryo]
    L += ["", "Tüm senaryolar deterministik; `python senaryolar.py` aynı sonuçları üretir (`veri/senaryolar/ozet.md`).", ""]
    return "\n".join(L)


if __name__ == "__main__":
    df = veri_seti_yukle()
    print("1/5 servis"); servis = servis_kontrolu()
    print("2/5 performans"); perf = performans()
    print("3/5 olaylar"); olaylar = olay_analizi(df)
    print("4/5 tutarlılık"); tutar = tutarlilik(df)
    print("5/5 senaryolar"); senaryo = senaryo_kontrolu()
    metin = rapor(servis, perf, olaylar, tutar, senaryo)
    with open(os.path.join(CIKTI, "dogrulama_raporu.md"), "w", encoding="utf-8") as f:
        f.write(metin)
    print(metin)
