"""AteşKes — Veri kalitesi kontrolleri (Ay 2 Hafta 6).

Sultan. VERI_STANDARDI.md'deki kuralları koda döker. Her kontrol bir `Bulgu` listesi döndürür;
rapor() bunları Markdown'a çevirir. Hem model veri setine hem de backend'in SQLite tablosuna
(bolgeler) uygulanabilir.

Çalıştırma:  python veri_kalitesi.py   → veri/model/veri_kalitesi_raporu.md
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

KLASOR = os.path.dirname(os.path.abspath(__file__))

# Fiziksel olarak mümkün aralıklar (Türkiye için). Dışındaki değer = hatalı ölçüm/birim karışıklığı.
ARALIKLAR = {
    "lat": (35.5, 42.5), "lon": (25.5, 45.0),
    "sicaklik": (-30, 50), "sicaklik_maks": (-30, 50),
    "nem": (0, 100), "nem_min": (0, 100),
    "ruzgar_hizi": (0, 150), "ruzgar_ort": (0, 150), "ruzgar_maks": (0, 200),
    "ruzgar_yonu": (0, 360), "yagis": (0, 300), "yagissiz_gun": (0, 250),
    "egim": (0, 90), "egim_ort": (0, 90), "egim_p90": (0, 90),
    "yukseklik": (-50, 4200), "yukseklik_ort": (-50, 4200), "yukseklik_metre": (-50, 4200),
    "egim_derece": (0, 90), "yangin_yonu_derece": (0, 360), "oncelik_skoru": (0, 1), "tahliye_skoru": (0, 1),
    "risk_skoru": (0, 1), "ffmc": (0, 101), "dmc": (0, 1000), "dc": (0, 2000), "isi": (0, 300),
    "bui": (0, 1000), "fwi": (0, 300), "yakit_ort": (0, 1),
}
ORAN_SUTUNLARI_ONEK = "oran_"


@dataclass
class Bulgu:
    kontrol: str
    sutun: str
    seviye: str      # "hata" | "uyari" | "bilgi"
    adet: int
    aciklama: str


def eksik_degerler(df: pd.DataFrame, zorunlu: list[str] | None = None) -> list[Bulgu]:
    b = []
    for s in df.columns:
        n = int(df[s].isna().sum())
        if n:
            sev = "hata" if zorunlu and s in zorunlu else "uyari"
            b.append(Bulgu("eksik", s, sev, n, f"%{100 * n / len(df):.2f} boş"))
    return b


def aralik_disi(df: pd.DataFrame) -> list[Bulgu]:
    b = []
    for s in df.columns:
        if s in ARALIKLAR:
            lo, hi = ARALIKLAR[s]
        elif s.startswith(ORAN_SUTUNLARI_ONEK):
            lo, hi = 0, 1
        else:
            continue
        x = pd.to_numeric(df[s], errors="coerce")
        n = int(((x < lo) | (x > hi)).sum())
        if n:
            b.append(Bulgu("aralik", s, "hata", n, f"[{lo}, {hi}] dışında; örnek: {x[(x < lo) | (x > hi)].iloc[:3].tolist()}"))
    return b


def tekrarlar(df: pd.DataFrame, anahtar: list[str]) -> list[Bulgu]:
    if not all(k in df.columns for k in anahtar):
        return []
    n = int(df.duplicated(subset=anahtar).sum())
    return [Bulgu("tekrar", "+".join(anahtar), "hata", n, "aynı anahtarla birden fazla satır")] if n else []


def geometri_kontrol(df: pd.DataFrame, lat="lat", lon="lon", sinir: tuple | None = None) -> list[Bulgu]:
    """Koordinat geçerliliği: sayı mı, EPSG:4326 aralığında mı, lat/lon yer değiştirmiş mi, kapsam içinde mi.
    geopandas varsa nokta geometrilerinin geçerliliği de denetlenir."""
    b = []
    la, lo = pd.to_numeric(df[lat], errors="coerce"), pd.to_numeric(df[lon], errors="coerce")
    n = int((la.isna() | lo.isna()).sum())
    if n:
        b.append(Bulgu("geometri", f"{lat},{lon}", "hata", n, "sayısal olmayan koordinat"))
    n = int(((la.abs() > 90) | (lo.abs() > 180)).sum())
    if n:
        b.append(Bulgu("geometri", f"{lat},{lon}", "hata", n, "EPSG:4326 dışında (proje koordinatı olabilir)"))
    # Türkiye'de enlem 35.5-42.5, boylam 25.5-45: enlem Türkiye dışında ama değerler ters çevrilince
    # içeri düşüyorsa büyük olasılıkla yer değiştirmiştir
    (a0, a1), (o0, o1) = ARALIKLAR["lat"], ARALIKLAR["lon"]
    n = int((~la.between(a0, a1) & lo.between(a0, a1) & la.between(o0, o1)).sum())
    if n:
        b.append(Bulgu("geometri", f"{lat},{lon}", "uyari", n, "lat/lon yer değiştirmiş olabilir"))
    if sinir:
        a0, o0, a1, o1 = sinir
        n = int((~(la.between(a0, a1) & lo.between(o0, o1))).sum())
        if n:
            b.append(Bulgu("geometri", f"{lat},{lon}", "uyari", n, f"çalışma alanı {sinir} dışında"))
    try:
        import geopandas as gpd
        g = gpd.GeoSeries(gpd.points_from_xy(lo, la), crs="EPSG:4326")
        n = int((~g.is_valid | g.is_empty).sum())
        if n:
            b.append(Bulgu("geometri", "geometry", "hata", n, "geçersiz/boş geometri (geopandas)"))
    except ImportError:
        pass
    return b


def zaman_kontrol(df: pd.DataFrame, sutun: str) -> list[Bulgu]:
    if sutun not in df.columns:
        return []
    t = pd.to_datetime(df[sutun], errors="coerce", utc=True)
    b = []
    n = int(t.isna().sum() - df[sutun].isna().sum())
    if n:
        b.append(Bulgu("zaman", sutun, "hata", n, "ISO 8601'e çevrilemeyen tarih"))
    n = int((t > pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=16)).sum())
    if n:
        b.append(Bulgu("zaman", sutun, "uyari", n, "gelecekte (16 günden ileri) tarih"))
    return b


def sabit_sutunlar(df: pd.DataFrame) -> list[Bulgu]:
    return [Bulgu("sabit", s, "uyari", len(df), "tek değerli sütun (özellik olarak bilgi taşımaz)")
            for s in df.columns if df[s].nunique(dropna=False) <= 1 and len(df) > 1]


def kontrol_et(df: pd.DataFrame, anahtar: list[str], tarih: str | None = None, zorunlu=None, sinir=None) -> list[Bulgu]:
    b = eksik_degerler(df, zorunlu) + aralik_disi(df) + tekrarlar(df, anahtar) + sabit_sutunlar(df)
    if "lat" in df.columns and "lon" in df.columns:
        b += geometri_kontrol(df, sinir=sinir)
    if tarih:
        b += zaman_kontrol(df, tarih)
    return b


def rapor(baslik: str, df: pd.DataFrame, bulgular: list[Bulgu], ek: list[str] | None = None) -> str:
    hata = sum(1 for x in bulgular if x.seviye == "hata")
    satir = [f"## {baslik}", "", f"{len(df):,} satır × {df.shape[1]} sütun — **{hata} hata**, "
             f"{len(bulgular) - hata} uyarı/bilgi", ""]
    if bulgular:
        satir += ["| Kontrol | Sütun | Seviye | Adet | Açıklama |", "|---|---|---|---|---|"]
        satir += [f"| {x.kontrol} | `{x.sutun}` | {x.seviye} | {x.adet} | {x.aciklama} |" for x in bulgular]
    else:
        satir.append("Tüm kontroller geçti.")
    if ek:
        satir += [""] + ek
    return "\n".join(satir + [""])


def veri_seti_raporu() -> str:
    from veri_seti import BBOX, CIKTI, OZELLIKLER
    parcalar = ["# Veri kalitesi raporu", ""]
    yol = os.path.join(CIKTI, "veri_seti.csv.gz")
    if os.path.exists(yol):
        df = pd.read_csv(yol, parse_dates=["tarih"])
        bul = kontrol_et(df, ["hucre_id", "tarih"], "tarih", zorunlu=list(OZELLIKLER) + ["hedef"], sinir=BBOX)
        yillik = df.groupby("yil").agg(satir=("hedef", "size"), yangin=("hedef", "sum"))
        ek = ["**Yıllara göre yeni yangın sayısı**", "", "| Yıl | Satır | Yeni yangın | Oran |", "|---|---|---|---|"]
        ek += [f"| {y} | {int(r.satir):,} | {int(r.yangin)} | %{100 * r.yangin / r.satir:.3f} |" for y, r in yillik.iterrows()]
        ozet = df[list(OZELLIKLER)].describe().T[["mean", "min", "max"]].round(2)
        ek += ["", "**Özellik özetleri**", "", "| Özellik | Ort. | Min | Maks |", "|---|---|---|---|"]
        ek += [f"| `{s}` | {r['mean']} | {r['min']} | {r['max']} |" for s, r in ozet.iterrows()]
        parcalar.append(rapor("Model veri seti (veri/model/veri_seti.csv.gz)", df, bul, ek))
    fy = os.path.join(CIKTI, "firms_mugla.csv")
    if os.path.exists(fy):
        f = pd.read_csv(fy).rename(columns={"latitude": "lat", "longitude": "lon"})
        bul = kontrol_et(f, ["lat", "lon", "acq_date", "acq_time", "satellite"], "acq_date", sinir=BBOX)
        tip = f["type"].value_counts().to_dict()
        guven = f["confidence"].value_counts().to_dict()
        ek = [f"Tespit tipi dağılımı (0=bitki örtüsü, 2=statik kaynak, 3=açık deniz): {tip}",
              f"Güven dağılımı (l/n/h): {guven} — modelde yalnızca type=0 ve n/h kullanılır."]
        parcalar.append(rapor("FIRMS VIIRS tespitleri (Muğla bbox)", f, bul, ek))
    db = os.path.join(KLASOR, "..", "backend", "veriler.db")
    if os.path.exists(db):
        with sqlite3.connect(db) as c:
            try:
                b = pd.read_sql("SELECT * FROM bolgeler", c)
                parcalar.append(rapor("Backend SQLite `bolgeler` tablosu", b,
                                      kontrol_et(b, ["bolge_id"], "guncelleme_zamani",
                                                 zorunlu=["bolge_id", "lat", "lon", "risk_skoru"])))
            except Exception as e:
                parcalar.append(f"## Backend SQLite\n\nOkunamadı: {e}\n")
    return "\n".join(parcalar)


if __name__ == "__main__":
    from veri_seti import CIKTI
    metin = veri_seti_raporu()
    os.makedirs(CIKTI, exist_ok=True)
    with open(os.path.join(CIKTI, "veri_kalitesi_raporu.md"), "w", encoding="utf-8") as f:
        f.write(metin)
    print(metin[:3000])
