"""AteşKes — Tahliye önceliklendirmesi ve müdahale planı (Ay 4, Hafta 15).

Sultan.

Her kritik alan (hastane, huzurevi, okul, otel, kamp, köy...) için:
  öncelik         : alan tipinin ağırlığı (hesaplamalar.ONCELIK_AGIRLIKLARI)
  tehdit          : aktif yangınların bu noktaya etkisi (yayilim.TehditAlani, 0-1)
  tahliye_skoru   : öncelik × tehdit   (planda "Risk × Priority" — risk yerine
                    artık AKTİF YANGINA göre tehdit kullanılıyor)
  yangin_varis_dk : yangının tahmini ulaşma süresi
  tahliye_dk      : güvenli bölgeye en iyi rotanın süresi
  guvenlik_payi_dk: yangin_varis_dk − tahliye_dk − hazırlık süresi
                    → NEGATİF ise yangın tahliye bitmeden ulaşabilir: ACİL.
Sıralama: önce durum (ACİL > HAZIRLIK > İZLE), sonra tahliye_skoru, sonra güvenlik payı.

Müdahale (itfaiye) rotası: yangına baş (rüzgar altı) yönünden değil, en yavaş
yayıldığı arka/kanat tarafından yaklaşılır — orman yangını müdahalesinin
temel güvenlik kuralı ("arkadan ve kanattan bağla").
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from hesaplamalar import oncelik_skoru
from rota import MaliyetAyarlari, RotaMotoru, RotaSonucu
from yayilim import TehditAlani, YanginNoktasi

ROTA_UCU_TIPLERI = {"itfaiye", "toplanma_alani"}  # kritik alan değil, rota ucu
HAZIRLIK_DK = {"hastane": 45, "huzurevi": 40, "okul": 25, "saglik_ocagi": 20,
               "otel": 30, "kamp": 15, "koy": 30, "mahalle": 30}  # uyarıdan araçların yola çıkmasına kadar
VARSAYILAN_HAZIRLIK_DK = 25
IZLEME_ESIGI = 0.05   # bunun altındaki tehdit → listeye alınmaz


@dataclass
class TahliyeKaydi:
    sira: int
    isim: str
    tip: str
    lat: float
    lon: float
    oncelik: float
    tehdit: float
    tahliye_skoru: float
    durum: str
    yangin_varis_dk: float | None
    tahliye_dk: float | None
    hazirlik_dk: int
    guvenlik_payi_dk: float | None
    guvenlik_payi_kotu_dk: float | None   # yangın %35 daha hızlı ilerlerse
    rota_uzunluk_km: float | None
    aciklama: str

    def sozluk(self):
        return asdict(self)


def _durum(tehdit, pay):
    if tehdit >= 0.5 or (pay is not None and pay < 15):
        return "ACIL"
    if tehdit >= 0.15 or (pay is not None and pay < 60):
        return "HAZIRLIK"
    return "IZLE"


def tahliye_listesi(motor: RotaMotoru, kritik_alanlar: list[dict], tehdit_alani: TehditAlani,
                    toplanma_alanlari: list[dict] | None = None, rota_hesapla: bool = True,
                    ayar: MaliyetAyarlari | None = None):
    """Döner: (sıralı TahliyeKaydi listesi, {isim: RotaSonucu})"""
    ayar = ayar or MaliyetAyarlari()
    # Güvenli toplanma alanlarını graf düğümüne bağla (güvenli olanlar hedef olabilir)
    hedef_dugumler = None
    if toplanma_alanlari:
        hedefler = set()
        for t in toplanma_alanlari:
            n, mesafe = motor.bulucu.en_yakin(t["lat"], t["lon"])
            if n is not None and mesafe < 300 and tehdit_alani.tehdit(t["lat"], t["lon"]) < 0.03:
                hedefler.add(n)
        hedef_dugumler = hedefler or None

    # Hafta 18: tüm alanlar için tek ters-Dijkstra (her alan için ayrı arama yerine)
    agac = agac_yedek = None
    if rota_hesapla:
        agac = motor.guvenli_bolge_agaci(tehdit_alani, "tahliye", ayar, hedef_dugumler=hedef_dugumler)

    kayitlar, rotalar = [], {}
    for alan in kritik_alanlar:
        if alan["tip"] in ROTA_UCU_TIPLERI:
            continue
        t = tehdit_alani.tehdit(alan["lat"], alan["lon"])
        if t < IZLEME_ESIGI:
            continue
        oncelik = oncelik_skoru(alan["tip"])
        varis_dk = tehdit_alani.ulasma_suresi_saat(alan["lat"], alan["lon"]) * 60
        varis_erken_dk = tehdit_alani.ulasma_suresi_saat(alan["lat"], alan["lon"], "erken") * 60
        hazirlik = HAZIRLIK_DK.get(alan["tip"], VARSAYILAN_HAZIRLIK_DK)

        rota: RotaSonucu | None = None
        if rota_hesapla:
            rota = agac.rota(alan["lat"], alan["lon"])
            if not rota.bulundu and hedef_dugumler is not None:  # toplanma alanına yol yoksa herhangi güvenli yola
                if agac_yedek is None:
                    agac_yedek = motor.guvenli_bolge_agaci(tehdit_alani, "tahliye", ayar)
                rota = agac_yedek.rota(alan["lat"], alan["lon"])
        tahliye_dk = rota.sure_dk if rota is not None and rota.bulundu else None
        pay = None if tahliye_dk is None else varis_dk - tahliye_dk - hazirlik
        pay_kotu = None if tahliye_dk is None else varis_erken_dk - tahliye_dk - hazirlik
        # Belirsizlik: yangın beklenenden hızlı ilerlerse pay negatife düşüyorsa en az HAZIRLIK
        durum = _durum(t, pay)
        if durum == "IZLE" and pay_kotu is not None and pay_kotu < 60:
            durum = "HAZIRLIK"
        if rota is not None and not rota.bulundu:
            durum = "ACIL"

        if rota is not None and not rota.bulundu:
            aciklama = "Karayoluyla güvenli bölgeye açık rota yok — deniz/hava tahliyesi veya yerinde korunma değerlendirilmeli."
        elif pay is not None and pay < 0:
            aciklama = f"Yangın ~{varis_dk:.0f} dk'da ulaşabilir; hazırlık+tahliye {hazirlik + tahliye_dk:.0f} dk sürer. HEMEN başlatılmalı."
        elif pay is not None:
            aciklama = (f"Güvenlik payı {pay:.0f} dk (yangın ~{varis_dk:.0f} dk, hazırlık {hazirlik} dk, yol {tahliye_dk:.0f} dk); "
                        f"yangın beklenenden hızlıysa {pay_kotu:.0f} dk.")
        else:
            aciklama = f"Yangın ~{varis_dk:.0f} dk'da ulaşabilir."

        kayitlar.append(TahliyeKaydi(
            sira=0, isim=alan.get("isim", "isimsiz"), tip=alan["tip"], lat=alan["lat"], lon=alan["lon"],
            oncelik=oncelik, tehdit=round(t, 3), tahliye_skoru=round(oncelik * t, 3), durum=durum,
            yangin_varis_dk=round(varis_dk, 1) if math.isfinite(varis_dk) else None,
            tahliye_dk=None if tahliye_dk is None else round(tahliye_dk, 1), hazirlik_dk=hazirlik,
            guvenlik_payi_dk=None if pay is None else round(pay, 1),
            guvenlik_payi_kotu_dk=None if pay_kotu is None else round(pay_kotu, 1),
            rota_uzunluk_km=round(rota.uzunluk_m / 1000, 2) if rota is not None and rota.bulundu else None,
            aciklama=aciklama,
        ))
        if rota is not None:
            rotalar[f'{alan.get("isim", "isimsiz")}|{alan["lat"]:.5f},{alan["lon"]:.5f}'] = rota

    durum_sirasi = {"ACIL": 0, "HAZIRLIK": 1, "IZLE": 2}
    kayitlar.sort(key=lambda k: (durum_sirasi[k.durum], -k.tahliye_skoru,
                                 k.guvenlik_payi_dk if k.guvenlik_payi_dk is not None else -1e9))
    for i, k in enumerate(kayitlar, 1):
        k.sira = i
    return kayitlar, rotalar


def mudahale_noktasi(yangin: YanginNoktasi, mesafe_m: float = 600.0):
    """Yangının en yavaş yayıldığı yönde (genelde rüzgarın geldiği taraf), mesafe_m uzaktaki nokta."""
    arka = min(range(0, 360, 5), key=yangin.yon_carpani)
    lat = yangin.lat + mesafe_m * math.cos(math.radians(arka)) / 111_320
    lon = yangin.lon + mesafe_m * math.sin(math.radians(arka)) / (111_320 * math.cos(math.radians(yangin.lat)))
    return lat, lon, arka


def mudahale_plani(motor: RotaMotoru, yangin: YanginNoktasi, tehdit_alani: TehditAlani,
                   itfaiyeler: list[dict], ayar: MaliyetAyarlari | None = None) -> dict:
    """Her itfaiye istasyonundan yangının arka tarafına rota; en hızlı olanı önerir."""
    ayar = ayar or MaliyetAyarlari()
    hedef_lat, hedef_lon, yon = mudahale_noktasi(yangin, max(tehdit_alani.yasak_yaricap_m * 2.4, 600))
    adaylar = []
    for itf in itfaiyeler:
        r = motor.rota_bul(itf["lat"], itf["lon"], hedef_lat, hedef_lon, tehdit_alani, "itfaiye", ayar)
        if r.bulundu:
            adaylar.append((itf, r))
    if not adaylar:
        return {"bulundu": False, "aciklama": "Hiçbir istasyondan yangının arka tarafına güvenli rota yok."}
    adaylar.sort(key=lambda a: a[1].sure_dk)
    itf, r = adaylar[0]
    return {
        "bulundu": True, "istasyon": itf.get("isim", "itfaiye"), "rota": r,
        "yaklasma_yonu_derece": yon,
        "hedef": (hedef_lat, hedef_lon),
        "alternatifler": [{"istasyon": a.get("isim"), "sure_dk": round(b.sure_dk, 1)} for a, b in adaylar[1:]],
        "aciklama": (f"{itf.get('isim', 'İstasyon')} → yangının {yon}° yönündeki (rüzgar üstü/arka) tarafına "
                     f"{r.uzunluk_m/1000:.1f} km, ~{r.sure_dk:.0f} dk. Baş (rüzgar altı) yönünden yaklaşılmıyor."),
    }
