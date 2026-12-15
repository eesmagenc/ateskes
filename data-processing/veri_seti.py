"""AteşKes — Model veri seti (Ay 2 Hafta 5-8, Ay 3 Hafta 9).

Sultan. Muğla ve çevresi için 2019-2024 yangın sezonlarında (Mayıs-Ekim) her
(hücre, gün) çifti bir satır:

  hedef  : o gün hücrede YENİ bir yangın tespiti var mı (1/0)
  feature: o günün hava durumu + FWI bileşenleri + hücrenin arazisi (eğim, yükseklik, örtü)

Kaynaklar (hepsi ücretsiz, anahtarsız):
  * NASA FIRMS VIIRS S-NPP 375 m yıllık Türkiye arşivi (type=0: bitki örtüsü yangını)
  * Open-Meteo Historical API (ERA5 tabanlı günlük hava)
  * AWS Terrain Tiles (SRTM) → yükseklik/eğim
  * ESA WorldCover 2021 → arazi örtüsü oranları

"Yeni yangın" tanımı: hücrede o gün tespit var VE önceki 3 günde aynı hücre ya da 8 komşusunda
tespit yok. Süren bir yangının 2., 3. günü "tutuşma" değildir; bu satırlar veri setinden
ÇIKARILIR (ne pozitif ne negatif) → model "yangın yayılıyor" değil "yangın çıkma riski" öğrenir.

Çalıştırma:  python veri_seti.py      (ilk sefer ~5-10 dk, sonra önbellekten saniyeler)
Çıktı:       veri/model/veri_seti.csv.gz, veri/model/firms_mugla.csv, veri/model/hucreler.csv
"""
from __future__ import annotations

import io
import json
import math
import os
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd

from arazi_ortusu import SINIFLAR, YAKIT, arazi_indir
from dem import dem_indir
from fwi import BASLANGIC, fwi_gun

KLASOR = os.path.dirname(os.path.abspath(__file__))
HAM = os.path.join(KLASOR, "veri", "ham")          # büyük ham dosyalar (git'e girmez)
CIKTI = os.path.join(KLASOR, "veri", "model")

BBOX = (36.55, 27.20, 37.60, 29.45)   # Muğla ve çevresi (min_lat, min_lon, max_lat, max_lon)
HUCRE = 0.1                            # derece (~11 km × 9 km)
HAVA_IZGARA = 0.25                     # ERA5 çözünürlüğü — daha sık nokta yeni bilgi eklemez
YILLAR = list(range(2019, 2025))
SEZON = (5, 10)                        # Mayıs-Ekim (örnekleme); FWI 1 Mart'tan itibaren biriktirilir
FWI_BASLANGIC_AYI = 3
YENI_YANGIN_GUN = 3

FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/data/country/viirs-snpp/{y}/viirs-snpp_{y}_Turkey.csv"
METEO_URL = "https://archive-api.open-meteo.com/v1/archive"
METEO_DEGISKENLER = ["temperature_2m_max", "relative_humidity_2m_min", "wind_speed_10m_mean",
                     "wind_speed_10m_max", "precipitation_sum"]

OZELLIKLER = {
    # ad: (açıklama, birim, normalizasyon notu)
    "sicaklik_maks": ("Günlük en yüksek sıcaklık", "°C", "ham (ağaç modelleri ölçek bağımsız)"),
    "nem_min": ("Günlük en düşük bağıl nem", "%", "ham"),
    "ruzgar_ort": ("Günlük ortalama rüzgar (10 m)", "km/s", "ham"),
    "ruzgar_maks": ("Günlük en yüksek rüzgar (10 m)", "km/s", "ham"),
    "yagis": ("Günlük toplam yağış", "mm", "ham"),
    "yagissiz_gun": ("Son ≥1 mm yağıştan beri geçen gün", "gün", "ham, 1 Mart'tan sayılır"),
    "ffmc": ("FWI: ince ölü yakıt nem kodu", "-", "0-101"),
    "dmc": ("FWI: humus nem kodu", "-", "0-∞"),
    "dc": ("FWI: kuraklık kodu", "-", "0-∞"),
    "isi": ("FWI: ilk yayılma indeksi", "-", "0-∞"),
    "bui": ("FWI: yanabilir yakıt indeksi", "-", "0-∞"),
    "fwi": ("FWI: yangın hava indeksi", "-", "0-∞; EFFIS sınıfları"),
    "yukseklik_ort": ("Hücre ortalama yükseklik", "m", "ham"),
    "egim_ort": ("Hücre ortalama eğim", "derece", "ham"),
    "egim_p90": ("Hücredeki eğimin 90. yüzdeliği (dik arazi oranı)", "derece", "ham"),
    "oran_agac": ("Ağaç örtüsü oranı", "0-1", "oran"),
    "oran_maki": ("Çalı/maki oranı", "0-1", "oran"),
    "oran_cayir": ("Çayır oranı", "0-1", "oran"),
    "oran_tarim": ("Tarım oranı", "0-1", "oran"),
    "oran_yerlesim": ("Yerleşim oranı", "0-1", "oran"),
    "yakit_ort": ("Ortalama yakıt çarpanı (arazi_ortusu.YAKIT)", "0-1", "oran"),
    "yil_gunu_sin": ("Mevsimsellik: sin(2π·gün/365)", "-", "-1..1"),
    "yil_gunu_cos": ("Mevsimsellik: cos(2π·gün/365)", "-", "-1..1"),
}


# ---------------------------------------------------------------------------
# Hücreler (statik özellikler)
# ---------------------------------------------------------------------------
def hucreleri_olustur() -> pd.DataFrame:
    yol = os.path.join(CIKTI, "hucreler.csv")
    if os.path.exists(yol):
        return pd.read_csv(yol)
    min_lat, min_lon, max_lat, max_lon = BBOX
    print("  arazi örtüsü (WorldCover) okunuyor...")
    arazi = arazi_indir(*BBOX, hedef_cozunurluk_m=100)
    print("  DEM indiriliyor (zoom 11, ~60 m)...")
    dem = dem_indir(*BBOX, z=11, onbellek_klasoru=os.path.join(HAM, "dem_karolari"))
    dem._turev_hesapla()

    satirlar = []
    lat_kenar = np.arange(min_lat, max_lat - 1e-9, HUCRE)
    lon_kenar = np.arange(min_lon, max_lon - 1e-9, HUCRE)
    for i, la in enumerate(lat_kenar):
        for j, lo in enumerate(lon_kenar):
            oran = arazi.sinif_oranlari(la, lo, la + HUCRE, lo + HUCRE)
            if oran.get("su", 0) > 0.7:
                continue  # neredeyse tamamı deniz/göl
            # DEM örnekleri (hücre içinde 8×8 nokta)
            ys, eg = [], []
            for a in np.linspace(la + HUCRE / 16, la + HUCRE * 15 / 16, 8):
                for b in np.linspace(lo + HUCRE / 16, lo + HUCRE * 15 / 16, 8):
                    ys.append(dem.yukseklik_al(a, b))
                    eg.append(dem.egim_al(a, b))
            yakit = sum(YAKIT[kod] * oran.get(ad, 0) for kod, ad in SINIFLAR.items())
            satirlar.append({
                "hucre_id": f"h_{i:02d}_{j:02d}", "satir": i, "sutun": j,
                "lat": round(la + HUCRE / 2, 4), "lon": round(lo + HUCRE / 2, 4),
                "yukseklik_ort": round(float(np.mean(ys)), 1), "egim_ort": round(float(np.mean(eg)), 2),
                "egim_p90": round(float(np.percentile(eg, 90)), 2),
                "oran_agac": round(oran.get("agac", 0), 4), "oran_maki": round(oran.get("cali_maki", 0), 4),
                "oran_cayir": round(oran.get("cayir", 0), 4), "oran_tarim": round(oran.get("tarim", 0), 4),
                "oran_yerlesim": round(oran.get("yerlesim", 0), 4), "oran_su": round(oran.get("su", 0), 4),
                "yakit_ort": round(yakit, 4),
            })
    df = pd.DataFrame(satirlar)
    # Her hücreye en yakın ERA5 hava noktası
    df["hava_lat"] = (np.round((df["lat"] - 0.125) / HAVA_IZGARA) * HAVA_IZGARA + 0.125).round(3)
    df["hava_lon"] = (np.round((df["lon"] - 0.125) / HAVA_IZGARA) * HAVA_IZGARA + 0.125).round(3)
    os.makedirs(CIKTI, exist_ok=True)
    df.to_csv(yol, index=False)
    return df


# ---------------------------------------------------------------------------
# FIRMS
# ---------------------------------------------------------------------------
def firms_indir() -> pd.DataFrame:
    yol = os.path.join(CIKTI, "firms_mugla.csv")
    if os.path.exists(yol):
        return pd.read_csv(yol, parse_dates=["acq_date"])
    import requests
    os.makedirs(HAM, exist_ok=True)
    parcalar = []
    min_lat, min_lon, max_lat, max_lon = BBOX
    for y in YILLAR:
        ham = os.path.join(HAM, f"viirs_{y}_turkey.csv")
        if not os.path.exists(ham):
            print(f"  FIRMS {y} indiriliyor...")
            r = requests.get(FIRMS_URL.format(y=y), timeout=300)
            r.raise_for_status()
            with open(ham, "wb") as f:
                f.write(r.content)
        d = pd.read_csv(ham)
        d = d[(d.latitude.between(min_lat, max_lat)) & (d.longitude.between(min_lon, max_lon))]
        parcalar.append(d)
    df = pd.concat(parcalar, ignore_index=True)
    df["acq_date"] = pd.to_datetime(df["acq_date"])
    os.makedirs(CIKTI, exist_ok=True)
    df.to_csv(yol, index=False)
    return df


# ---------------------------------------------------------------------------
# Hava + FWI
# ---------------------------------------------------------------------------
def hava_indir(hucreler: pd.DataFrame) -> pd.DataFrame:
    yol = os.path.join(HAM, "hava_gunluk.csv.gz")
    if os.path.exists(yol):
        return pd.read_csv(yol, parse_dates=["tarih"])
    import requests
    noktalar = hucreler[["hava_lat", "hava_lon"]].drop_duplicates().values.tolist()
    print(f"  {len(noktalar)} ERA5 noktası × {len(YILLAR)} sezon")
    parca_klasor = os.path.join(HAM, "hava_parcalar")
    os.makedirs(parca_klasor, exist_ok=True)
    parcalar = []
    for y in YILLAR:
        for k in range(0, len(noktalar), 10):
            parca_yolu = os.path.join(parca_klasor, f"{y}_{k:03d}.csv")
            if os.path.exists(parca_yolu):          # kaldığı yerden devam
                parcalar.append(pd.read_csv(parca_yolu))
                continue
            grup = noktalar[k:k + 10]
            params = {"latitude": ",".join(str(a) for a, _ in grup), "longitude": ",".join(str(b) for _, b in grup),
                      "start_date": f"{y}-{FWI_BASLANGIC_AYI:02d}-01", "end_date": f"{y}-{SEZON[1]:02d}-31",
                      "daily": ",".join(METEO_DEGISKENLER), "timezone": "Europe/Istanbul"}
            r = None
            for deneme in range(6):
                try:
                    r = requests.get(METEO_URL, params=params, timeout=120)
                    if r.status_code == 200:
                        break
                    print(f"    HTTP {r.status_code}, bekleniyor...")
                except requests.RequestException as e:
                    print(f"    bağlantı hatası ({type(e).__name__}), tekrar denenecek")
                time.sleep(15 * (deneme + 1))
            if r is None or r.status_code != 200:
                raise RuntimeError(f"Open-Meteo {y} grup {k} alınamadı; tekrar çalıştırınca kaldığı yerden devam eder")
            yanit = r.json()
            yanit = yanit if isinstance(yanit, list) else [yanit]
            grup_df = []
            for (a, b), j in zip(grup, yanit):
                d = pd.DataFrame(j["daily"])
                d["hava_lat"], d["hava_lon"] = a, b
                grup_df.append(d)
            g = pd.concat(grup_df, ignore_index=True)
            g.to_csv(parca_yolu, index=False)
            parcalar.append(g)
            print(f"    {y} grup {k // 10 + 1}/{math.ceil(len(noktalar) / 10)} tamam")
            time.sleep(2)
    df = pd.concat(parcalar, ignore_index=True).rename(columns={
        "time": "tarih", "temperature_2m_max": "sicaklik_maks", "relative_humidity_2m_min": "nem_min",
        "wind_speed_10m_mean": "ruzgar_ort", "wind_speed_10m_max": "ruzgar_maks", "precipitation_sum": "yagis"})
    df["tarih"] = pd.to_datetime(df["tarih"])
    df.to_csv(yol, index=False)
    return df


def fwi_ekle(hava: pd.DataFrame) -> pd.DataFrame:
    """Her hava noktası ve yıl için 1 Mart'tan itibaren FWI zinciri + yağışsız gün sayısı."""
    parcalar = []
    for (a, b, y), g in hava.groupby(["hava_lat", "hava_lon", hava["tarih"].dt.year]):
        g = g.sort_values("tarih").copy()
        durum = dict(BASLANGIC)
        sonuc, yagissiz, sayac = [], [], 0
        for r in g.itertuples():
            T = r.sicaklik_maks if pd.notna(r.sicaklik_maks) else 20.0
            H = r.nem_min if pd.notna(r.nem_min) else 50.0
            W = r.ruzgar_ort if pd.notna(r.ruzgar_ort) else 10.0
            P = r.yagis if pd.notna(r.yagis) else 0.0
            f = fwi_gun(durum, T, H, W, P, r.tarih.month)
            durum = {"ffmc": f.ffmc, "dmc": f.dmc, "dc": f.dc}
            sonuc.append((f.ffmc, f.dmc, f.dc, f.isi, f.bui, f.fwi))
            sayac = 0 if P >= 1.0 else sayac + 1
            yagissiz.append(sayac)
        g[["ffmc", "dmc", "dc", "isi", "bui", "fwi"]] = np.round(np.array(sonuc), 2)
        g["yagissiz_gun"] = yagissiz
        parcalar.append(g)
    return pd.concat(parcalar, ignore_index=True)


# ---------------------------------------------------------------------------
# Etiket ve birleştirme
# ---------------------------------------------------------------------------
def etiketle(firms: pd.DataFrame, hucreler: pd.DataFrame) -> pd.DataFrame:
    min_lat, min_lon, _, _ = BBOX
    f = firms[(firms["type"] == 0) & (firms["confidence"].isin(["n", "h"]))].copy()
    f["satir"] = ((f.latitude - min_lat) // HUCRE).astype(int)
    f["sutun"] = ((f.longitude - min_lon) // HUCRE).astype(int)
    gun = f.groupby(["satir", "sutun", "acq_date"]).size().rename("tespit_sayisi").reset_index()
    aktif = set(zip(gun.satir, gun.sutun, gun.acq_date))

    def yeni_mi(s, c, t):
        for k in range(1, YENI_YANGIN_GUN + 1):
            onceki = t - pd.Timedelta(days=k)
            for ds in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if (s + ds, c + dc, onceki) in aktif:
                        return False
        return True

    gun["yeni"] = [yeni_mi(s, c, t) for s, c, t in zip(gun.satir, gun.sutun, gun.acq_date)]
    return gun


def veri_seti_olustur() -> pd.DataFrame:
    os.makedirs(CIKTI, exist_ok=True)
    print("1/4 Hücreler (statik arazi özellikleri)")
    hucreler = hucreleri_olustur()
    print(f"    {len(hucreler)} kara hücresi")
    print("2/4 FIRMS VIIRS arşivi")
    firms = firms_indir()
    print(f"    {len(firms)} tespit (bbox içi, filtresiz)")
    print("3/4 Hava arşivi + FWI")
    hava = fwi_ekle(hava_indir(hucreler))
    print("4/4 Birleştirme ve etiketleme")
    gun = etiketle(firms, hucreler)

    hava = hava[hava["tarih"].dt.month.between(*SEZON)]
    df = hucreler.merge(hava, on=["hava_lat", "hava_lon"], how="inner")
    anahtar = gun.rename(columns={"acq_date": "tarih"})
    df = df.merge(anahtar, on=["satir", "sutun", "tarih"], how="left")
    df["tespit_sayisi"] = df["tespit_sayisi"].fillna(0).astype(int)
    surer = (df["tespit_sayisi"] > 0) & (df["yeni"] == False)  # noqa: E712
    df = df[~surer].copy()
    df["hedef"] = ((df["tespit_sayisi"] > 0) & (df["yeni"] == True)).astype(int)  # noqa: E712
    doy = df["tarih"].dt.day_of_year
    df["yil_gunu_sin"] = np.sin(2 * np.pi * doy / 365).round(4)
    df["yil_gunu_cos"] = np.cos(2 * np.pi * doy / 365).round(4)
    df["yil"] = df["tarih"].dt.year
    df = df.drop(columns=["yeni"]).sort_values(["tarih", "hucre_id"]).reset_index(drop=True)
    df.to_csv(os.path.join(CIKTI, "veri_seti.csv.gz"), index=False)
    print(f"    {len(df)} satır, {int(df.hedef.sum())} yeni yangın (oran %{100 * df.hedef.mean():.2f}); "
          f"{int(surer.sum())} süren-yangın satırı çıkarıldı")
    return df


def veri_seti_yukle() -> pd.DataFrame:
    return pd.read_csv(os.path.join(CIKTI, "veri_seti.csv.gz"), parse_dates=["tarih"])


if __name__ == "__main__":
    veri_seti_olustur()
