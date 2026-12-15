"""AteşKes — Risk modeli eğitimi ve değerlendirmesi (Ay 3 Hafta 9-12).

Sultan. veri_seti.py'nin ürettiği (hücre, gün) tablosunda 4 yaklaşımı karşılaştırır:

  1. kural_v2      : hesaplamalar.risk_skoru (sıcaklık/nem/rüzgar/eğim ağırlıklı toplam) — model değil, referans
  2. fwi           : Kanada FWI indeksi tek başına (fwi.fwi_risk_skoru)
  3. lojistik      : standartlaştırılmış özellikler + lojistik regresyon (açıklanabilir taban)
  4. hgb           : HistGradientBoosting (ağaç tabanlı, etkileşimleri yakalar)

Sızıntı önlemleri
  * ZAMANSAL bölme: geliştirme 2019-2023, test 2024. Rastgele bölme yapılmaz; aynı
    yangının komşu günleri hem eğitimde hem testte olursa skor şişer.
  * Etikette kullanılan FIRMS bilgisi özelliklere girmez (geçmiş yangın sayısı vb. yok).
  * Model seçimi ve kalibrasyon ileri-zincirli yıllık doğrulamanın katman-dışı tahminleriyle yapılır
    (2020..2023, her yıl yalnızca kendinden önceki yıllarla eğitilmiş modelle); 2024 hiç görülmez.

Metrikler: ROC-AUC, PR-AUC (dengesiz veri için asıl metrik), Brier, en riskli %10'da yakalama
(recall@%10) ve isabet (precision@%10), taban orana göre kazanç (lift).

Çalıştırma:  python model_egitimi.py
Çıktı:       modeller/risk_model_v1.joblib, modeller/risk_model_v1.json, veri/model/model_raporu.md
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from fwi import fwi_risk_skoru
from hesaplamalar import risk_skoru
from veri_seti import CIKTI, OZELLIKLER, veri_seti_yukle

KLASOR = os.path.dirname(os.path.abspath(__file__))
MODEL_KLASOR = os.path.join(KLASOR, "modeller")
MODEL_ADI = "risk_model_v1"

TEST_YILI = 2024
UYARI_ORANI = 0.10   # "en riskli %10 hücre-gün" alarm bütçesi

OZELLIK_LISTESI = list(OZELLIKLER)


# ---------------------------------------------------------------------------
# Metrikler
# ---------------------------------------------------------------------------
def ust_dilim(y, p, oran=UYARI_ORANI):
    """En yüksek skorlu `oran` kadar satıra alarm verilirse: recall, precision, lift."""
    y = np.asarray(y)
    p = np.asarray(p)
    k = max(1, int(round(len(p) * oran)))
    idx = np.argsort(-p, kind="stable")[:k]
    tp = int(y[idx].sum())
    pozitif = int(y.sum())
    recall = tp / pozitif if pozitif else float("nan")
    precision = tp / k
    taban = pozitif / len(y) if len(y) else float("nan")
    return {"recall": recall, "precision": precision, "lift": precision / taban if taban else float("nan"),
            "alarm_sayisi": k, "yakalanan": tp, "pozitif": pozitif}


def metrikler(y, p, olasilik_mi=True) -> dict:
    y = np.asarray(y)
    p = np.asarray(p, dtype=float)
    d = {"roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p), "taban_oran": float(y.mean())}
    if olasilik_mi:   # skor (olasılık değil) için Brier anlamsız → hiç yazılmaz (JSON'da NaN da olmaz)
        d["brier"] = brier_score_loss(y, np.clip(p, 0, 1))
    u = ust_dilim(y, p)
    d.update({"recall_ust10": u["recall"], "precision_ust10": u["precision"], "lift_ust10": u["lift"]})
    return {k: round(float(v), 4) for k, v in d.items()}


def kalibrasyon_tablosu(y, p, kova=10) -> pd.DataFrame:
    """Olasılık kovalarına göre tahmin edilen vs gerçekleşen yangın oranı (güvenilirlik eğrisi)."""
    df = pd.DataFrame({"y": y, "p": p})
    df["kova"] = pd.qcut(df["p"].rank(method="first"), kova, labels=False)
    t = df.groupby("kova").agg(ort_tahmin=("p", "mean"), gercek_oran=("y", "mean"), n=("y", "size"))
    return t.round(5)


# ---------------------------------------------------------------------------
# Modeller
# ---------------------------------------------------------------------------
def kural_skoru(df: pd.DataFrame) -> np.ndarray:
    return np.array([risk_skoru(t, w, h, e) for t, w, h, e in
                     zip(df.sicaklik_maks, df.ruzgar_maks, df.nem_min, df.egim_ort)], dtype=float)


def fwi_skoru(df: pd.DataFrame) -> np.ndarray:
    return np.array([fwi_risk_skoru(f) for f in df.fwi], dtype=float)


def lojistik_kur():
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.5))


# Monoton kısıtlar (Ay 6): fiziksel olarak riski ARTIRMASI gereken (+1) ve AZALTMASI gereken (-1) özellikler.
# Az pozitif örnekle (≈200 yangın) kısıtsız model gürültüyü ezberleyip "sıcaklık artınca risk düşer" gibi
# ters ilişkiler öğreniyordu (dogrulama.py, bölüm 4). Kısıt ileri-zincirli doğrulamada PR-AUC'yi de iyileştirdi.
ARTIRAN = {"sicaklik_maks", "ruzgar_ort", "ruzgar_maks", "yagissiz_gun", "ffmc", "dmc", "dc", "isi", "bui", "fwi"}
AZALTAN = {"nem_min", "yagis"}


def monoton_kisitlar(ozellikler=None):
    return [1 if f in ARTIRAN else -1 if f in AZALTAN else 0 for f in (ozellikler or OZELLIK_LISTESI)]


def hgb_kur():
    return HistGradientBoostingClassifier(monotonic_cst=monoton_kisitlar(),learning_rate=0.05, max_iter=300, max_leaf_nodes=8,
                                          min_samples_leaf=500, l2_regularization=2.0,
                                          early_stopping=True, validation_fraction=0.15, random_state=42)


class KalibreModel:
    """Ham model + katman-dışı tahminlerden öğrenilmiş Platt kalibrasyonu. joblib ile kaydedilir."""

    def __init__(self, model, kalibrator, ozellikler):
        self.model = model
        self.kalibrator = kalibrator
        self.ozellikler = list(ozellikler)

    def ham_skor(self, X: pd.DataFrame) -> np.ndarray:
        return self.model.predict_proba(X[self.ozellikler])[:, 1]

    def olasilik(self, X: pd.DataFrame) -> np.ndarray:
        return self.kalibrator.predict(self.ham_skor(X))


def onem_sirasi(model, X, y, n=8) -> list[tuple[str, float]]:
    """Permütasyon önemi (PR-AUC düşüşü) — doğrulama yılında."""
    from sklearn.inspection import permutation_importance
    r = permutation_importance(model, X, y, scoring="average_precision", n_repeats=3, random_state=0,
                               n_jobs=1, max_samples=min(len(X), 60000))
    sira = sorted(zip(X.columns, r.importances_mean), key=lambda t: -t[1])
    return [(a, round(float(v), 4)) for a, v in sira[:n]]


# ---------------------------------------------------------------------------
# Hata analizi
# ---------------------------------------------------------------------------
def hata_analizi(test: pd.DataFrame, p: np.ndarray) -> dict:
    k = max(1, int(round(len(p) * UYARI_ORANI)))
    esik = float(np.sort(p)[::-1][k - 1])
    t = test.assign(p=p, alarm=p >= esik)
    yanlis_alarm = t[t.alarm & (t.hedef == 0)]
    kacan = t[~t.alarm & (t.hedef == 1)]
    yakalanan = t[t.alarm & (t.hedef == 1)]

    def ozet(d):
        if len(d) == 0:
            return {}
        return {"n": int(len(d)), "ay_dagilimi": {int(a): int(n) for a, n in d.tarih.dt.month.value_counts().sort_index().items()},
                "ort_fwi": round(float(d.fwi.mean()), 1), "ort_nem": round(float(d.nem_min.mean()), 1),
                "ort_agac_maki": round(float((d.oran_agac + d.oran_maki).mean()), 3),
                "ort_yerlesim": round(float(d.oran_yerlesim.mean()), 3),
                "ort_tarim": round(float(d.oran_tarim.mean()), 3)}

    return {"esik": round(esik, 5), "yanlis_alarm": ozet(yanlis_alarm), "kacan": ozet(kacan), "yakalanan": ozet(yakalanan)}


# ---------------------------------------------------------------------------
# Ana akış
# ---------------------------------------------------------------------------
def _platt_kur(ham, y):
    """Platt (sigmoid) kalibrasyonu: logit(ham skor) → olasılık. Az pozitifte isotonic'ten kararlı."""
    z = np.log(np.clip(ham, 1e-6, 1 - 1e-6) / (1 - np.clip(ham, 1e-6, 1 - 1e-6))).reshape(-1, 1)
    return LogisticRegression(C=1e6, max_iter=1000).fit(z, y)


class PlattKalibrator:
    def __init__(self, lr):
        self.lr = lr

    def predict(self, ham):
        ham = np.clip(np.asarray(ham, dtype=float), 1e-6, 1 - 1e-6)
        return self.lr.predict_proba(np.log(ham / (1 - ham)).reshape(-1, 1))[:, 1]


def egit_ve_degerlendir(df: pd.DataFrame | None = None, kaydet: bool = True) -> dict:
    """İleri-zincirli yıllık doğrulama (2020..2023: her yıl kendinden ÖNCEKİ yıllarla eğitilir),
    birleştirilmiş katman-dışı tahminlerle model seçimi + Platt kalibrasyonu; son model 2019-2023 ile
    eğitilir, 2024 test yılı en sona kadar hiç görülmez."""
    df = veri_seti_yukle() if df is None else df
    gelistirme = df[df.yil < TEST_YILI]
    test = df[df.yil == TEST_YILI]
    X_t, y_t = test[OZELLIK_LISTESI], test.hedef.values
    katlar = [int(y) for y in sorted(gelistirme.yil.unique()) if y > gelistirme.yil.min()]
    print(f"geliştirme {len(gelistirme)} satır ({int(gelistirme.hedef.sum())} yangın), doğrulama katları {katlar} "
          f"| test {TEST_YILI}: {len(test)} ({int(y_t.sum())})")

    sonuc = {"dogrulama": {}, "test": {}, "katlar": katlar}
    skorlar_t = {}

    # Katman-dışı (out-of-fold) tahminler
    oof = {ad: [] for ad in ("kural_v2", "fwi", "lojistik", "hgb")}
    oof_y = []
    for k in katlar:
        e, d = gelistirme[gelistirme.yil < k], gelistirme[gelistirme.yil == k]
        oof_y.append(d.hedef.values)
        oof["kural_v2"].append(kural_skoru(d))
        oof["fwi"].append(fwi_skoru(d))
        for ad, kur in (("lojistik", lojistik_kur), ("hgb", hgb_kur)):
            m = kur().fit(e[OZELLIK_LISTESI], e.hedef.values)
            oof[ad].append(m.predict_proba(d[OZELLIK_LISTESI])[:, 1])
    y_oof = np.concatenate(oof_y)
    for ad in oof:
        oof[ad] = np.concatenate(oof[ad])
        sonuc["dogrulama"][ad] = metrikler(y_oof, oof[ad], olasilik_mi=False)

    # Kural tabanlı referanslar test yılında
    for ad, f in (("kural_v2", kural_skoru), ("fwi", fwi_skoru)):
        skorlar_t[ad] = f(test)
        sonuc["test"][ad] = metrikler(y_t, skorlar_t[ad], olasilik_mi=False)

    # Öğrenen modeller: tüm geliştirme yıllarıyla yeniden eğit, OOF'tan Platt kalibrasyonu
    modeller = {}
    for ad, kur in (("lojistik", lojistik_kur), ("hgb", hgb_kur)):
        m = kur().fit(gelistirme[OZELLIK_LISTESI], gelistirme.hedef.values)
        kal = PlattKalibrator(_platt_kur(oof[ad], y_oof))
        km = KalibreModel(m, kal, OZELLIK_LISTESI)
        modeller[ad] = km
        sonuc["dogrulama"][ad]["brier_kalibre"] = round(float(brier_score_loss(y_oof, kal.predict(oof[ad]))), 6)
        p_t = km.olasilik(X_t)
        skorlar_t[ad] = p_t
        sonuc["test"][ad] = metrikler(y_t, p_t, olasilik_mi=True)
        sonuc["test"][ad]["brier_ham"] = round(float(brier_score_loss(y_t, km.ham_skor(X_t))), 6)
    sonuc["test"]["_her_zaman_taban_oran"] = {"brier": round(float(brier_score_loss(
        y_t, np.full(len(y_t), gelistirme.hedef.mean()))), 6)}

    # Model seçimi: birleştirilmiş doğrulama PR-AUC'si (test yılı seçimde kullanılmaz)
    secilen = max(("lojistik", "hgb"), key=lambda a: (sonuc["dogrulama"][a]["pr_auc"], sonuc["dogrulama"][a]["roc_auc"]))
    km = modeller[secilen]
    sonuc["secilen"] = secilen
    son_kat = gelistirme[gelistirme.yil == katlar[-1]]
    sonuc["onem"] = onem_sirasi(km.model, son_kat[OZELLIK_LISTESI], son_kat.hedef.values)
    sonuc["hata_analizi"] = hata_analizi(test, skorlar_t[secilen])
    sonuc["kalibrasyon_test"] = kalibrasyon_tablosu(y_t, skorlar_t[secilen], kova=5).reset_index().to_dict("records")
    taban = float(gelistirme.hedef.mean())
    egitim = gelistirme
    sonuc["kayit"] = {
        "model": MODEL_ADI, "algoritma": secilen, "olusturma": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ozellikler": {a: {"aciklama": OZELLIKLER[a][0], "birim": OZELLIKLER[a][1]} for a in OZELLIK_LISTESI},
        "egitim_yillari": sorted(int(y) for y in gelistirme.yil.unique()), "dogrulama": f"ileri-zincirli yıllık, katlar {katlar}",
        "test_yili": TEST_YILI, "kalibrasyon": "Platt (katman-dışı tahminler)",
        "satir_sayisi": {"egitim": int(len(egitim)), "test": int(len(test))},
        "egitim_taban_oran": round(taban, 6),
        "alarm_esigi_ust10": sonuc["hata_analizi"]["esik"],
        "metrikler_dogrulama": sonuc["dogrulama"][secilen],
        "metrikler_test": sonuc["test"][secilen],
        "hedef_tanimi": "Hücrede (0.1°) o gün VIIRS ile yeni bitki örtüsü yangını tespiti (önceki 3 günde komşu hücreler dahil tespit yok)",
        "kapsam": "Muğla ve çevresi, Mayıs-Ekim. Başka bölge/mevsimde doğrulanmadı.",
    }
    if kaydet:
        os.makedirs(MODEL_KLASOR, exist_ok=True)
        joblib.dump(km, os.path.join(MODEL_KLASOR, f"{MODEL_ADI}.joblib"), compress=3)
        with open(os.path.join(MODEL_KLASOR, f"{MODEL_ADI}.json"), "w", encoding="utf-8") as f:
            json.dump(sonuc["kayit"], f, ensure_ascii=False, indent=2)
        rapor_yaz(sonuc, df)
    return sonuc


def rapor_yaz(s: dict, df: pd.DataFrame):
    satir = ["# Risk modeli v1 — değerlendirme raporu", "",
             f"Oluşturma: {s['kayit']['olusturma']}  ·  Seçilen model: **{s['secilen']}** (doğrulama PR-AUC'sine göre)", "",
             "## Veri", "",
             f"- {len(df):,} hücre-gün, {int(df.hedef.sum())} yeni yangın (taban oran %{100 * df.hedef.mean():.3f})",
             f"- Geliştirme 2019-{TEST_YILI - 1} (ileri-zincirli yıllık doğrulama, katlar {s['katlar']}) · test {TEST_YILI}",
             f"- {df.hucre_id.nunique()} kara hücresi (0.1°), Mayıs-Ekim", "",
             f"## Test yılı ({TEST_YILI}) sonuçları", "",
             "| Yaklaşım | ROC-AUC | PR-AUC | Brier | Recall@%10 | Precision@%10 | Lift@%10 |",
             "|---|---|---|---|---|---|---|"]
    for ad, m in s["test"].items():
        if ad.startswith("_"):
            continue
        b = f"{m['brier']:.6f}" if "brier" in m else "—"
        satir.append(f"| {ad} | {m['roc_auc']:.3f} | {m['pr_auc']:.4f} | {b} | {m['recall_ust10']:.2f} | "
                     f"{m['precision_ust10']:.4f} | {m['lift_ust10']:.1f}× |")
    satir += ["", f"Taban oran (test): %{100 * next(iter(s['test'].values()))['taban_oran']:.3f}. "
              "PR-AUC rastgele tahminde taban orana eşittir; kural/FWI satırları olasılık değil skor olduğu için Brier verilmez.", "",
              f"Karşılaştırma: her güne taban oranı veren sabit tahminin Brier'i {s['test']['_her_zaman_taban_oran']['brier']:.6f}.", "",
              f"## Doğrulama (ileri-zincirli, katlar {s['katlar']} birleşik)", "", "| Yaklaşım | ROC-AUC | PR-AUC | Recall@%10 | Lift@%10 |", "|---|---|---|---|---|"]
    for ad, m in s["dogrulama"].items():
        satir.append(f"| {ad} | {m['roc_auc']:.3f} | {m['pr_auc']:.4f} | {m['recall_ust10']:.2f} | {m['lift_ust10']:.1f}× |")
    satir += ["", "## En etkili özellikler (permütasyon önemi, son doğrulama yılında PR-AUC düşüşü)", ""]
    satir += [f"{i}. `{a}` — {v:+.4f}" for i, (a, v) in enumerate(s["onem"], 1)]
    satir += ["", "## Kalibrasyon (test yılı, 5 kova)", "", "| Kova | Ort. tahmin | Gerçek oran | n |", "|---|---|---|---|"]
    for r in s["kalibrasyon_test"]:
        satir.append(f"| {int(r['kova'])} | {r['ort_tahmin']:.4f} | {r['gercek_oran']:.4f} | {int(r['n'])} |")
    h = s["hata_analizi"]
    satir += ["", "## Hata analizi (en riskli %10'a alarm verildiğinde)", "",
              f"Alarm eşiği: olasılık ≥ {h['esik']}", "",
              "| Grup | n | Ort. FWI | Ort. nem | Ağaç+maki | Yerleşim | Tarım | Aylar |", "|---|---|---|---|---|---|---|---|"]
    for ad, etiket in (("yakalanan", "Doğru alarm"), ("yanlis_alarm", "Yanlış alarm"), ("kacan", "Kaçan yangın")):
        d = h[ad]
        if d:
            satir.append(f"| {etiket} | {d['n']} | {d['ort_fwi']} | {d['ort_nem']} | {d['ort_agac_maki']} | "
                         f"{d['ort_yerlesim']} | {d['ort_tarim']} | {d['ay_dagilimi']} |")
    satir += ["", "## Sınırlamalar", "",
              "- Etiket uydu tespitidir: küçük/kısa yangınlar ve bulut altı kaçabilir; tarımsal anız yakma da 'yangın' görünür.",
              "- Hava verisi ERA5 (~25 km): vadi/yamaç ölçeğindeki rüzgarı ve nemi göremez.",
              "- İnsan kaynaklı tutuşma (yol, yerleşim yakınlığı, piknik alanı) özelliklerde yok; yanlış alarmların büyük kısmı",
              "  'hava çok riskli ama kimse yakmadı' günleridir — bu modelin değil problemin doğası.",
              "- Arazi örtüsü 2021 haritasıdır; 2021 büyük yangınlarından sonra yanmış alanlar 'ağaç' görünmeye devam edebilir.",
              "- Model Muğla Mayıs-Ekim için doğrulandı; başka il/mevsimde kural tabanlı skora düşülmesi önerilir (risk_modeli.py bunu yapar).", ""]
    with open(os.path.join(CIKTI, "model_raporu.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(satir))


if __name__ == "__main__":
    # Modül adıyla içe aktar: aksi halde KalibreModel "__main__.KalibreModel" olarak pickle'lanır ve
    # backend/risk_modeli.py modeli yükleyemez.
    import model_egitimi
    s = model_egitimi.egit_ve_degerlendir()
    print(json.dumps(s["test"], ensure_ascii=False, indent=1))
    print("seçilen:", s["secilen"], "| önem:", s["onem"][:5])
