"""AteşKes — Yangına ve eğime duyarlı rota motoru (Ay 4, Hafta 13-16).

Sultan. Hafta 3 notebook'undaki toplamsal maliyetin yerine geçer.

MALİYET MODELİ (her kenar için, birim: saniye)
    süre       = uzunluk / hız(yol_tipi, eğim, araç)
    maliyet    = süre × erişilebilirlik(yol_tipi)
                      × (1 + w_tehdit · tehdit)               ← yangın tehdidi
                      × (1 + w_egim · max(0, |eğim| − 10) / 10) ← dik yol güvenlik payı
    tehdit ≥ eşik  veya  |eğim| > aracın sınırı  →  kenar KAPALI (geçilemez)

Neden böyle?
  * Her çarpan ≥ 1 → maliyet her zaman pozitif → A* ve Dijkstra doğru çalışır
    (eski formüldeki "− Öncelik" maliyeti negatif yapabiliyordu).
  * Birim tek: saniye. "Bu rota 4 dk daha uzun ama yangın bölgesine girmiyor"
    diye jüriye/kullanıcıya doğrudan anlatılabilir.
  * Öncelik bir yolun değil, HEDEFİN özelliği → tahliye.py hedef sırasında kullanır.

A* SEZGİSİ (heuristic)
    h(n) = kuş uçuşu mesafe(n, hedef) / aracın en yüksek hızı
  Gerçek maliyet ≥ uzunluk / v_maks ≥ kuş uçuşu / v_maks olduğu için bu sezgi
  hiçbir zaman fazla tahmin etmez (admissible) → A* en iyi rotayı garanti eder.
"""
from __future__ import annotations

import heapq
import itertools
import math
import time
from dataclasses import asdict, dataclass, field

import networkx as nx

from hesaplamalar import haversine_mesafe
from yol_agi import DugumBulucu

# ---------------------------------------------------------------------------
# Araç profilleri ve yol tipi katsayıları (Hafta 13: erişilebilirlik katsayıları)
# ---------------------------------------------------------------------------
ARAC_PROFILLERI = {
    # Ağır arazöz: 10-18 ton, dik ve stabilize yolda yavaş, %25 üstü riskli.
    "itfaiye": {
        "hiz_kmsa": {"ana_yol": 60, "tali_yol": 40, "servis": 20, "orman_yolu": 20},
        "erisilebilirlik": {"ana_yol": 1.0, "tali_yol": 1.0, "servis": 1.15, "orman_yolu": 1.3},
        "maks_egim_yuzde": 25.0,   # üstü: ağır ceza (zorunlu değilse kullanma)
        "kapat_egim_yuzde": 32.0,  # üstü: kapalı
        "yokus_yukari_k": 0.06,   # %3'ün üstündeki her 1 puan eğim hızı ~%6 düşürür
    },
    # Binek araçla tahliye: daha hızlı, orman yolunda (bozuk zemin, panik) daha riskli.
    "tahliye": {
        "hiz_kmsa": {"ana_yol": 70, "tali_yol": 45, "servis": 25, "orman_yolu": 15},
        "erisilebilirlik": {"ana_yol": 1.0, "tali_yol": 1.0, "servis": 1.1, "orman_yolu": 1.6},
        "maks_egim_yuzde": 30.0,
        "kapat_egim_yuzde": 38.0,
        "yokus_yukari_k": 0.03,
    },
}
DEM_EGIM_TAVANI = 35.0  # 30 m DEM'in yol eğiminde ürettiği aşırı değerleri kırp (bkz. yol_agi.egimleri_hesapla)


@dataclass
class MaliyetAyarlari:
    """Duyarlılık (sensitivity) testlerinde değiştirilen ağırlıklar."""
    w_tehdit: float = 6.0        # tehdit=0.5 olan yolda maliyet ×4
    w_egim: float = 0.5          # %20 eğimde maliyet ×1.5
    w_sinir_ustu: float = 1.0    # aracın maks eğiminin üstündeki her 1 puan için ek ×(1 + 1.0)
    tehdit_esigi: float = 0.6    # bu tehdidin üstündeki yollar kapalı
    egim_siniri: bool = True     # aracın kapatma eğiminin üstündeki yollar kapalı
    sadece_mesafe: bool = False  # True → klasik "en kısa yol" (karşılaştırma için)


def egim_hiz_carpani(egim_yuzde: float, profil: dict) -> float:
    g = max(min(egim_yuzde, DEM_EGIM_TAVANI), -DEM_EGIM_TAVANI)
    if g > 0:
        return 1.0 / (1.0 + profil["yokus_yukari_k"] * max(0.0, g - 3.0))
    return 1.0 / (1.0 + 0.03 * max(0.0, -g - 6.0))  # dik inişte fren/güvenlik


# ---------------------------------------------------------------------------
# Sonuç nesnesi
# ---------------------------------------------------------------------------
@dataclass
class RotaSonucu:
    bulundu: bool
    profil: str
    dugumler: list = field(default_factory=list)
    koordinatlar: list = field(default_factory=list)   # [(lat, lon), ...]
    uzunluk_m: float = 0.0
    sure_dk: float = 0.0           # saf seyahat süresi (tehdit çarpanı hariç)
    maliyet: float = 0.0           # A*'ın minimize ettiği değer (saniye-eşdeğeri)
    maks_egim_yuzde: float = 0.0
    dik_yol_m: float = 0.0         # |eğim| > %15 olan kısım
    maks_tehdit: float = 0.0
    tehditli_yol_m: float = 0.0    # tehdit > 0.3 olan kısım
    yol_tipi_m: dict = field(default_factory=dict)
    genisletilen_dugum: int = 0
    hesap_ms: float = 0.0
    baslangic_sapma_m: float = 0.0  # istenen nokta ile yola bağlanılan düğüm arası
    hedef_sapma_m: float = 0.0
    aciklama: list = field(default_factory=list)

    def ozet(self) -> dict:
        d = asdict(self)
        d.pop("dugumler")
        d.pop("koordinatlar")
        for k in ("uzunluk_m", "dik_yol_m", "tehditli_yol_m", "baslangic_sapma_m", "hedef_sapma_m"):
            d[k] = round(d[k])
        for k in ("sure_dk", "maliyet", "maks_egim_yuzde", "maks_tehdit", "hesap_ms"):
            d[k] = round(d[k], 2)
        d["yol_tipi_m"] = {k: round(v) for k, v in d["yol_tipi_m"].items()}
        return d

    def geojson(self, ozellikler: dict | None = None) -> dict:
        return {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [[round(lon, 6), round(lat, 6)] for lat, lon in self.koordinatlar]},
            "properties": {**self.ozet(), **(ozellikler or {})},
        }


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------
class RotaMotoru:
    def __init__(self, G: nx.DiGraph):
        self.G = G
        self.bulucu = DugumBulucu(G)
        # Düğümün bağlı olduğu en iyi yol tipi (güvenli nokta seçerken "ana yol üstünde mi?")
        sira = {"ana_yol": 0, "tali_yol": 1, "servis": 2, "orman_yolu": 3}
        self.dugum_yol_tipi = {}
        for u, v, d in G.edges(data=True):
            for n in (u, v):
                eski = self.dugum_yol_tipi.get(n)
                if eski is None or sira[d["yol_tipi"]] < sira[eski]:
                    self.dugum_yol_tipi[n] = d["yol_tipi"]

    # -- yardımcılar ---------------------------------------------------
    def konum(self, n):
        d = self.G.nodes[n]
        return d["lat"], d["lon"]

    def _tehdit(self, n, tehdit_alani):
        if tehdit_alani is None:
            return 0.0
        return tehdit_alani.tehdit(*self.konum(n))

    def kenar_maliyeti(self, u, v, d, profil, ayar: MaliyetAyarlari, tehdit_alani):
        """Döner: (maliyet_sn, saf_sure_sn) ya da kapalıysa None."""
        L = d["uzunluk_m"]
        if ayar.sadece_mesafe:
            return L, L / (profil["hiz_kmsa"][d["yol_tipi"]] / 3.6)
        g = d["egim_yuzde"]
        # Ay 4 duyarlılık analizinden ders: sert %25 sınırı, DEM'de %25.1 ölçülen TEK
        # segment yüzünden itfaiyeyi 11 km dolaştırıyordu. 30 m DEM'in yol eğimi
        # belirsizliği birkaç puan → sınırın hemen üstü kapatılmaz, ağır cezalanır;
        # yalnızca açıkça geçilemez eğimler (kapat_egim_yuzde) kapatılır.
        if ayar.egim_siniri and abs(g) > profil["kapat_egim_yuzde"]:
            return None
        t = max(self._tehdit(u, tehdit_alani), self._tehdit(v, tehdit_alani))
        if t >= ayar.tehdit_esigi:
            return None
        hiz = profil["hiz_kmsa"][d["yol_tipi"]] / 3.6 * egim_hiz_carpani(g, profil)
        sure = L / hiz
        maliyet = (sure * profil["erisilebilirlik"][d["yol_tipi"]]
                   * (1 + ayar.w_tehdit * t)
                   * (1 + ayar.w_egim * max(0.0, min(abs(g), DEM_EGIM_TAVANI) - 10.0) / 10.0)
                   * (1 + ayar.w_sinir_ustu * max(0.0, min(abs(g), DEM_EGIM_TAVANI) - profil["maks_egim_yuzde"])))
        return maliyet, sure

    def _guvenli_dugum(self, lat, lon, tehdit_alani, ayar):
        """Noktaya en yakın, tehdit eşiğinin altındaki düğüm (yangının içine bağlanmamak için)."""
        kosul = None
        if tehdit_alani is not None and not ayar.sadece_mesafe:
            kosul = lambda n: self._tehdit(n, tehdit_alani) < ayar.tehdit_esigi
        return self.bulucu.en_yakin(lat, lon, kosul)

    # -- arama ---------------------------------------------------------
    def _ara(self, kaynak, hedef_mi, sezgi, profil, ayar, tehdit_alani):
        """Genel A* (sezgi=0 → Dijkstra). Döner: (yol, maliyet, genişletilen)."""
        sayac = itertools.count()
        g = {kaynak: 0.0}
        ebeveyn = {kaynak: None}
        kuyruk = [(sezgi(kaynak), next(sayac), kaynak)]
        kapali = set()
        while kuyruk:
            _, _, n = heapq.heappop(kuyruk)
            if n in kapali:
                continue
            if hedef_mi(n):
                yol = []
                while n is not None:
                    yol.append(n)
                    n = ebeveyn[n]
                return yol[::-1], g[yol[0]], len(kapali)
            kapali.add(n)
            for m, d in self.G[n].items():
                if m in kapali:
                    continue
                km = self.kenar_maliyeti(n, m, d, profil, ayar, tehdit_alani)
                if km is None:
                    continue
                yeni = g[n] + km[0]
                if yeni < g.get(m, math.inf):
                    g[m] = yeni
                    ebeveyn[m] = n
                    heapq.heappush(kuyruk, (yeni + sezgi(m), next(sayac), m))
        return None, math.inf, len(kapali)

    def _sonuc_olustur(self, yol, maliyet, genisletilen, t0, profil_adi, profil, ayar, tehdit_alani):
        s = RotaSonucu(bulundu=True, profil=profil_adi, dugumler=yol, maliyet=maliyet / 60.0,
                       genisletilen_dugum=genisletilen)
        s.koordinatlar = [self.konum(n) for n in yol]
        sure = 0.0
        for u, v in zip(yol, yol[1:]):
            d = self.G[u][v]
            L = d["uzunluk_m"]
            s.uzunluk_m += L
            g = min(abs(d["egim_yuzde"]), DEM_EGIM_TAVANI)
            if L >= 20:  # çok kısa kenarlardaki eğim istatistiğe girmesin
                s.maks_egim_yuzde = max(s.maks_egim_yuzde, g)
            if g > 15:
                s.dik_yol_m += L
            t = max(self._tehdit(u, tehdit_alani), self._tehdit(v, tehdit_alani))
            s.maks_tehdit = max(s.maks_tehdit, t)
            if t > 0.3:
                s.tehditli_yol_m += L
            s.yol_tipi_m[d["yol_tipi"]] = s.yol_tipi_m.get(d["yol_tipi"], 0) + L
            sure += L / (profil["hiz_kmsa"][d["yol_tipi"]] / 3.6 * egim_hiz_carpani(d["egim_yuzde"], profil))
        s.sure_dk = sure / 60.0
        s.hesap_ms = (time.perf_counter() - t0) * 1000
        return s

    def rota_bul(self, bas_lat, bas_lon, hedef_lat, hedef_lon, tehdit_alani=None,
                 profil: str = "itfaiye", ayar: MaliyetAyarlari | None = None, sezgi_kullan: bool = True) -> RotaSonucu:
        ayar = ayar or MaliyetAyarlari()
        p = ARAC_PROFILLERI[profil]
        t0 = time.perf_counter()
        kaynak, sapma_b = self._guvenli_dugum(bas_lat, bas_lon, tehdit_alani, ayar)
        hedef, sapma_h = self._guvenli_dugum(hedef_lat, hedef_lon, tehdit_alani, ayar)
        if kaynak is None or hedef is None:
            return RotaSonucu(bulundu=False, profil=profil, aciklama=["Başlangıç veya hedef yakınında güvenli yol yok."])
        hlat, hlon = self.konum(hedef)
        v_maks = max(p["hiz_kmsa"].values()) / 3.6
        if ayar.sadece_mesafe:
            v_maks = 1.0  # maliyet = metre
        sezgi = (lambda n: haversine_mesafe(*self.konum(n), hlat, hlon) / v_maks) if sezgi_kullan else (lambda n: 0.0)
        yol, maliyet, gen = self._ara(kaynak, lambda n: n == hedef, sezgi, p, ayar, tehdit_alani)
        if yol is None:
            return RotaSonucu(bulundu=False, profil=profil, genisletilen_dugum=gen,
                              hesap_ms=(time.perf_counter() - t0) * 1000,
                              aciklama=["Hedefe güvenli bir rota bulunamadı: tüm bağlantılar yangın tehdidi veya eğim sınırı nedeniyle kapalı."])
        s = self._sonuc_olustur(yol, maliyet if not ayar.sadece_mesafe else maliyet, gen, t0, profil, p, ayar, tehdit_alani)
        if ayar.sadece_mesafe:
            s.maliyet = s.uzunluk_m / 60.0
        s.baslangic_sapma_m, s.hedef_sapma_m = sapma_b, sapma_h
        return s

    def guvenli_bolgeye_rota(self, bas_lat, bas_lon, tehdit_alani, profil: str = "tahliye",
                             ayar: MaliyetAyarlari | None = None, guvenli_esik: float = 0.03,
                             hedef_dugumler: set | None = None) -> RotaSonucu:
        """Tahliye: en yakın (maliyetçe) GÜVENLİ noktaya Dijkstra.
        Güvenli nokta = tehdit < guvenli_esik ve ana/tali yol üstünde
        (ya da hedef_dugumler verilmişse — ör. AFAD toplanma alanları — onlardan biri)."""
        ayar = ayar or MaliyetAyarlari()
        p = ARAC_PROFILLERI[profil]
        t0 = time.perf_counter()
        kaynak, sapma = self._guvenli_dugum(bas_lat, bas_lon, tehdit_alani, ayar)
        if kaynak is None:
            return RotaSonucu(bulundu=False, profil=profil, aciklama=["Başlangıç noktası yakınında açık yol yok."])

        def hedef_mi(n):
            if hedef_dugumler is not None and n not in hedef_dugumler:
                return False
            if hedef_dugumler is None and self.dugum_yol_tipi.get(n) not in ("ana_yol", "tali_yol"):
                return False
            return self._tehdit(n, tehdit_alani) < guvenli_esik

        yol, maliyet, gen = self._ara(kaynak, hedef_mi, lambda n: 0.0, p, ayar, tehdit_alani)
        if yol is None:
            return RotaSonucu(bulundu=False, profil=profil, genisletilen_dugum=gen,
                              aciklama=["Güvenli bölgeye açık rota yok — hava/deniz tahliyesi değerlendirilmeli."])
        s = self._sonuc_olustur(yol, maliyet, gen, t0, profil, p, ayar, tehdit_alani)
        s.baslangic_sapma_m = sapma
        return s


    # -- Hafta 18 performans: çok kaynaklı ters Dijkstra ----------------
    def guvenli_bolge_agaci(self, tehdit_alani, profil: str = "tahliye", ayar: MaliyetAyarlari | None = None,
                            guvenli_esik: float = 0.03, hedef_dugumler: set | None = None) -> "GuvenliBolgeAgaci":
        """TÜM düğümlerden en yakın güvenli noktaya giden en iyi rotaları TEK aramada bulur.

        N kritik alan için N ayrı Dijkstra yerine: bütün güvenli düğümler aynı anda
        kaynak olarak kuyruğa girer, kenarlar TERS yönde gezilir. Sonuç: her düğüm
        için "güvenli bölgeye kalan maliyet" ve "bir sonraki düğüm". Pilot bölgede
        tahliye listesi ~8 sn → <1 sn.
        """
        ayar = ayar or MaliyetAyarlari()
        p = ARAC_PROFILLERI[profil]
        t0 = time.perf_counter()
        kaynaklar = [n for n in self.G.nodes
                     if (n in hedef_dugumler if hedef_dugumler is not None
                         else self.dugum_yol_tipi.get(n) in ("ana_yol", "tali_yol"))
                     and self._tehdit(n, tehdit_alani) < guvenli_esik]
        mesafe = {n: 0.0 for n in kaynaklar}
        sonraki = {n: None for n in kaynaklar}
        sayac = itertools.count()
        kuyruk = [(0.0, next(sayac), n) for n in kaynaklar]
        heapq.heapify(kuyruk)
        kapali = set()
        while kuyruk:
            d, _, v = heapq.heappop(kuyruk)
            if v in kapali:
                continue
            kapali.add(v)
            for u, kenar in self.G.pred[v].items():  # u → v kenarı (ters gezinti)
                if u in kapali:
                    continue
                km = self.kenar_maliyeti(u, v, kenar, p, ayar, tehdit_alani)
                if km is None:
                    continue
                yeni = d + km[0]
                if yeni < mesafe.get(u, math.inf):
                    mesafe[u] = yeni
                    sonraki[u] = v
                    heapq.heappush(kuyruk, (yeni, next(sayac), u))
        return GuvenliBolgeAgaci(self, tehdit_alani, profil, ayar, mesafe, sonraki,
                                 (time.perf_counter() - t0) * 1000)


@dataclass
class GuvenliBolgeAgaci:
    motor: "RotaMotoru"
    tehdit_alani: object
    profil: str
    ayar: MaliyetAyarlari
    mesafe: dict
    sonraki: dict
    kurulum_ms: float

    def rota(self, lat, lon) -> RotaSonucu:
        t0 = time.perf_counter()
        kaynak, sapma = self.motor._guvenli_dugum(lat, lon, self.tehdit_alani, self.ayar)
        if kaynak is None or kaynak not in self.mesafe:
            return RotaSonucu(bulundu=False, profil=self.profil,
                              aciklama=["Güvenli bölgeye açık rota yok — hava/deniz tahliyesi değerlendirilmeli."])
        yol = [kaynak]
        while self.sonraki[yol[-1]] is not None:
            yol.append(self.sonraki[yol[-1]])
        s = self.motor._sonuc_olustur(yol, self.mesafe[kaynak], 0, t0, self.profil, ARAC_PROFILLERI[self.profil],
                                      self.ayar, self.tehdit_alani)
        s.baslangic_sapma_m = sapma
        return s


# ---------------------------------------------------------------------------
# Hafta 14: "Alternatif rota neden seçilmedi?" açıklaması
# ---------------------------------------------------------------------------
def rotalari_karsilastir(motor: RotaMotoru, bas, hedef, tehdit_alani, profil="itfaiye",
                         ayar: MaliyetAyarlari | None = None) -> dict:
    """AteşKes rotası ile klasik "en kısa yol" (navigasyon uygulaması gibi) rotasını karşılaştırır."""
    ayar = ayar or MaliyetAyarlari()
    onerilen = motor.rota_bul(*bas, *hedef, tehdit_alani, profil, ayar)
    en_kisa = motor.rota_bul(*bas, *hedef, None, profil, MaliyetAyarlari(sadece_mesafe=True))
    # En kısa rotayı GERÇEK koşullarda değerlendir (tehdit/eğim istatistikleri için)
    if en_kisa.bulundu:
        en_kisa = motor._sonuc_olustur(en_kisa.dugumler, 0.0, en_kisa.genisletilen_dugum, time.perf_counter(),
                                       profil, ARAC_PROFILLERI[profil], ayar, tehdit_alani)
    aciklama = []
    if onerilen.bulundu and en_kisa.bulundu:
        if onerilen.dugumler == en_kisa.dugumler:
            aciklama.append("Önerilen rota en kısa rotayla aynı: yol üzerinde yangın tehdidi veya aşırı eğim yok.")
        else:
            sinir = ARAC_PROFILLERI[profil]["maks_egim_yuzde"]
            if en_kisa.maks_tehdit >= ayar.tehdit_esigi:
                aciklama.append(f"En kısa rota yangın tehdidi %{en_kisa.maks_tehdit*100:.0f} olan bölgeden geçiyor "
                                f"(kapatma eşiği %{ayar.tehdit_esigi*100:.0f}); {en_kisa.tehditli_yol_m:.0f} m'si tehditli.")
            elif en_kisa.maks_tehdit > onerilen.maks_tehdit + 0.05:
                aciklama.append(f"En kısa rotada en yüksek yangın tehdidi %{en_kisa.maks_tehdit*100:.0f}, "
                                f"önerilen rotada %{onerilen.maks_tehdit*100:.0f}.")
            if en_kisa.maks_egim_yuzde > sinir:
                aciklama.append(f"En kısa rotada %{en_kisa.maks_egim_yuzde:.0f} eğimli yokuş var "
                                f"({profil} aracı sınırı %{sinir:.0f}).")
            elif en_kisa.dik_yol_m > onerilen.dik_yol_m + 50:
                aciklama.append(f"En kısa rotanın {en_kisa.dik_yol_m:.0f} m'si %15'ten dik; önerilen rotanın {onerilen.dik_yol_m:.0f} m'si.")
            orman_k = en_kisa.yol_tipi_m.get("orman_yolu", 0)
            orman_o = onerilen.yol_tipi_m.get("orman_yolu", 0)
            if orman_k > orman_o + 200:
                aciklama.append(f"En kısa rota {orman_k/1000:.1f} km orman yolu kullanıyor; önerilen {orman_o/1000:.1f} km.")
            fark_km = (onerilen.uzunluk_m - en_kisa.uzunluk_m) / 1000
            fark_dk = onerilen.sure_dk - en_kisa.sure_dk
            if fark_dk <= 0:
                aciklama.append(f"Önerilen rota {abs(fark_km):.1f} km {'daha uzun' if fark_km > 0 else 'daha kısa'} ama "
                                f"{abs(fark_dk):.1f} dk daha hızlı (en kısa rota yavaş/dik yollardan geçiyor).")
            else:
                aciklama.append(f"Güvenliğin bedeli: önerilen rota {fark_km:+.1f} km, {fark_dk:+.1f} dk.")
    elif onerilen.bulundu and not en_kisa.bulundu:
        aciklama.append("Klasik en kısa rota bulunamadı.")
    elif not onerilen.bulundu:
        aciklama.extend(onerilen.aciklama)
    onerilen.aciklama = aciklama
    return {"onerilen": onerilen, "en_kisa": en_kisa, "aciklama": aciklama}


# ---------------------------------------------------------------------------
# Hafta 16: Dinamik rota — koşullar değişince yeniden değerlendir
# ---------------------------------------------------------------------------
def rotayi_yeniden_degerlendir(motor: RotaMotoru, eski: RotaSonucu, yeni_tehdit, hedef,
                               ayar: MaliyetAyarlari | None = None) -> dict:
    """Eski rotayı yeni tehdit alanıyla kontrol eder; gerekirse yeniden hesaplar.
    Döner: {"durum": "gecerli"|"degisti"|"kesildi", "neden": str, "yeni": RotaSonucu, ...}"""
    ayar = ayar or MaliyetAyarlari()
    p = ARAC_PROFILLERI[eski.profil]
    kesilen_km = None
    km = 0.0
    yeni_maks_tehdit = 0.0
    for u, v in zip(eski.dugumler, eski.dugumler[1:]):
        d = motor.G[u][v]
        if motor.kenar_maliyeti(u, v, d, p, ayar, yeni_tehdit) is None and kesilen_km is None:
            kesilen_km = km
        yeni_maks_tehdit = max(yeni_maks_tehdit, motor._tehdit(u, yeni_tehdit))
        km += d["uzunluk_m"] / 1000

    bas = eski.koordinatlar[0]
    yeni = motor.rota_bul(*bas, *hedef, yeni_tehdit, eski.profil, ayar)
    if kesilen_km is not None:
        durum = "kesildi"
        neden = (f"Eski rota {kesilen_km:.1f}. km'de artık yangın tehdidi altında; "
                 f"yeni rota hesaplandı ({yeni.uzunluk_m/1000:.1f} km, {yeni.sure_dk:.0f} dk)." if yeni.bulundu
                 else f"Eski rota {kesilen_km:.1f}. km'de kesildi ve güvenli alternatif yok.")
    elif yeni.bulundu and yeni.dugumler != eski.dugumler:
        durum = "degisti"
        neden = (f"Eski rota hâlâ açık ama tehdit arttı (en yüksek %{yeni_maks_tehdit*100:.0f}); "
                 f"daha güvenli alternatif var ({yeni.uzunluk_m/1000:.1f} km, {yeni.sure_dk:.0f} dk).")
    else:
        durum = "gecerli"
        neden = "Koşullar değişti ama mevcut rota hâlâ en iyi seçenek."
    return {"durum": durum, "neden": neden, "kesilen_km": kesilen_km, "eski_rota_yeni_maks_tehdit": round(yeni_maks_tehdit, 3),
            "yeni": yeni}
