"""AteşKes ortak veri işleme modülü.

Sultan (Veri İşleme & Model) tarafından Hafta 1-2 kapsamında yazıldı;
Esma bu modülü FastAPI tarafında import edip /bolgeler endpoint'ine bağlayacak.
Fonksiyon imzaları 6 Aylık Aksiyon Planı'ndaki (Eylül 2026) tanımlarla birebir uyumludur.
"""
import math

# ---------------------------------------------------------------------------
# Hafta 1 — Eğim ve 4 faktörlü risk skoru
# ---------------------------------------------------------------------------

# Backend'deki yukseklik_cek() komşu noktaları hem enlemde hem boylamda
# 0.0009° ofsetle alıyor. 0.0009° enlem ≈ 100 m, ama 0.0009° BOYLAM
# ≈ 100 m × cos(enlem) — Muğla'da (~37°) ≈ 80 m. Eski formül bunu
# hesaba katmıyordu.
_VARSAYILAN_ENLEM = 37.0


def _gradyan(yukseklikler, nokta_araligi_metre, lat):
    """Merkezi fark: dz/dx = (doğu - batı) / 2dx, dz/dy = (kuzey - güney) / 2dy."""
    dy = nokta_araligi_metre
    dx = nokta_araligi_metre * math.cos(math.radians(lat if lat is not None else _VARSAYILAN_ENLEM))
    dz_dogu = (yukseklikler["dogu"] - yukseklikler["bati"]) / (2 * dx)
    dz_kuzey = (yukseklikler["kuzey"] - yukseklikler["guney"]) / (2 * dy)
    return dz_dogu, dz_kuzey


def egim_hesapla(yukseklikler, nokta_araligi_metre=100, lat=None):
    """yukseklikler: {"merkez":.., "kuzey":.., "guney":.., "dogu":.., "bati":..}
    lat: noktanın enlemi (boylam yönündeki gerçek mesafe için). Verilmezse 37°.
    Döner: eğim (derece).

    v2 (Ay 4): Eski "max |merkez - komşu| / mesafe" yöntemi standart değildi ve
    tek bir gürültülü komşuya aşırı duyarlıydı. Artık CBS yazılımlarının
    (QGIS/ArcGIS) kullandığı merkezi fark yöntemi kullanılıyor.
    """
    dz_dogu, dz_kuzey = _gradyan(yukseklikler, nokta_araligi_metre, lat)
    return round(math.degrees(math.atan(math.hypot(dz_dogu, dz_kuzey))), 1)


def egim_yonu_derece(yukseklikler, nokta_araligi_metre=100, lat=None):
    """Yokuş YUKARI yönün pusula açısı (0=kuzey, 90=doğu, 180=güney, 270=batı).
    Arazi düzse (eğim < 0.5°) None döner."""
    dz_dogu, dz_kuzey = _gradyan(yukseklikler, nokta_araligi_metre, lat)
    if math.degrees(math.atan(math.hypot(dz_dogu, dz_kuzey))) < 0.5:
        return None
    return round(math.degrees(math.atan2(dz_dogu, dz_kuzey)) % 360, 1)


_SEKIZ_YON = ["kuzey", "kuzeydogu", "dogu", "guneydogu", "guney", "guneybati", "bati", "kuzeybati"]


def aciyi_yone_cevir(derece):
    """Pusula açısını 8 yönden birine çevirir (ör. 100° → "dogu")."""
    return _SEKIZ_YON[int(((derece % 360) + 22.5) // 45) % 8]


def egim_yonu_belirle(yukseklikler, nokta_araligi_metre=100, lat=None):
    """Yokuş yukarı yönü 8 yönlü metin olarak döndürür (DB'deki egim_yonu alanı).
    v2: Eski sürüm sadece "en yüksek komşu"yu seçiyordu (4 yön); artık gerçek
    gradyan yönü 8 yöne yuvarlanıyor. Düz arazide "duz" döner."""
    derece = egim_yonu_derece(yukseklikler, nokta_araligi_metre, lat)
    return "duz" if derece is None else aciyi_yone_cevir(derece)


def _normalize(x, alt, ust):
    return min(max((x - alt) / (ust - alt), 0.0), 1.0)


# Normalizasyon aralıkları (Muğla yaz koşulları + literatür eşikleri).
# Hepsi tek yerde — kalibrasyon yapılırken sadece burası değişir.
RISK_ARALIKLARI = {
    "sicaklik": (10.0, 40.0),    # °C — 10 altı yangın açısından önemsiz, 40 üstü maksimum
    "nem": (15.0, 80.0),         # % — %15 altı aşırı kuru, %80 üstü pratikte yanmaz
    "ruzgar_hizi": (0.0, 50.0),  # km/s — Open-Meteo varsayılan birimi km/s
    "egim_derece": (0.0, 35.0),  # derece
}
RISK_AGIRLIKLARI = {"sicaklik": 0.28, "kuruluk": 0.28, "ruzgar": 0.24, "egim": 0.20}


def risk_skoru(sicaklik, ruzgar_hizi, nem, egim_derece):
    """4 faktörlü risk skoru (0-1).

    v2 (Ay 4): Eski formül ham değerleri (°C, km/s, %, derece) doğrudan
    topluyordu; sonuç pratikte hiç 0.35'i geçemiyordu (ör. 40°C, 50 km/s,
    %10 nem, 30° eğim → 0.31), yani haritada hiç "kritik" çıkmıyordu.
    Artık her faktör önce kendi fiziksel aralığında 0-1'e normalize ediliyor,
    sonra ağırlıklandırılıyor. Ağırlıkların toplamı 1 → skor doğal olarak 0-1.

    Örnek: 35°C, 20 km/s, %30 nem, 18.5° → 0.66 (yüksek)
           40°C, 50 km/s, %10 nem, 30°   → 0.97 (kritik)
           12°C,  5 km/s, %80 nem,  5°   → 0.08 (düşük)
    """
    s = _normalize(sicaklik, *RISK_ARALIKLARI["sicaklik"])
    k = 1.0 - _normalize(nem, *RISK_ARALIKLARI["nem"])
    r = _normalize(ruzgar_hizi, *RISK_ARALIKLARI["ruzgar_hizi"])
    e = _normalize(egim_derece, *RISK_ARALIKLARI["egim_derece"])
    a = RISK_AGIRLIKLARI
    return round(a["sicaklik"] * s + a["kuruluk"] * k + a["ruzgar"] * r + a["egim"] * e, 3)


# Kritik alan tipine göre öncelik ağırlığı
ONCELIK_AGIRLIKLARI = {
    "hastane": 1.0,      # yatağa bağlı hasta, kendi başına tahliye edilemez
    "huzurevi": 0.95,    # hareket kısıtlı yaşlılar
    "okul": 0.9,
    "saglik_ocagi": 0.85,
    "kamp": 0.85,        # Ay 4: orman içinde, çadır/karavan, yangına en açık nokta
    "otel": 0.8,         # Ay 4: yoğun nüfus, bölgeyi bilmeyen turist (2021 Marmaris'te oteller tahliye edildi)
    "koy": 0.7,
    "mahalle": 0.7,
    "tarim_alani": 0.5,
}


def oncelik_skoru(alan_tipi):
    return ONCELIK_AGIRLIKLARI.get(alan_tipi, 0.5)


# ---------------------------------------------------------------------------
# Hafta 2 — Mekânsal eşleştirme, tahliye skoru, yayılma tahmini
# ---------------------------------------------------------------------------

def haversine_mesafe(lat1, lon1, lat2, lon2):
    """İki nokta arası kuş uçuşu mesafe (metre)."""
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def en_yakin_kritik_alan(yangin_lat, yangin_lon, kritik_alanlar):
    """kritik_alanlar: [{"lat":.., "lon":.., "tip":"hastane", ...}, ...]
    Döner: (en_yakin_alan_dict, mesafe_metre) ya da (None, None) liste boşsa."""
    en_yakin, en_kisa = None, float("inf")
    for alan in kritik_alanlar:
        mesafe = haversine_mesafe(yangin_lat, yangin_lon, alan["lat"], alan["lon"])
        if mesafe < en_kisa:
            en_kisa, en_yakin = mesafe, alan
    return en_yakin, (None if en_yakin is None else en_kisa)


def tahliye_skoru(risk, oncelik):
    """Evacuation Score = Risk × Priority"""
    return round(risk * oncelik, 3)


YON_ACISI = {y: i * 45 for i, y in enumerate(_SEKIZ_YON)}


def aci_farki(a, b):
    """İki pusula açısı arasındaki en küçük fark (0-180)."""
    return abs((a - b + 180) % 360 - 180)


def ruzgar_egime_uyumlu_mu(ruzgar_yonu_derece, yokus_yukari_yon, tolerans_derece=45):
    """ruzgar_yonu_derece: meteorolojik kural — rüzgarın ESTİĞİ (geldiği) yön (0=kuzeyden).
    Yangın rüzgarın GİTTİĞİ yöne yayılır, bu yüzden 180 derece çeviriyoruz.
    yokus_yukari_yon: "kuzey".."kuzeybati" metni, "duz" ya da derece (sayı).
    Sonuç: rüzgarın gittiği yön ile yokuş yukarı yön örtüşüyor mu (bool)."""
    if yokus_yukari_yon is None or yokus_yukari_yon == "duz":
        return False
    hedef_aci = YON_ACISI[yokus_yukari_yon] if isinstance(yokus_yukari_yon, str) else yokus_yukari_yon
    ruzgarin_gittigi_yon = (ruzgar_yonu_derece + 180) % 360
    return aci_farki(ruzgarin_gittigi_yon, hedef_aci) <= tolerans_derece


# --- Yayılım çarpanları (literatürdeki pratik kurallar) ---
# Rüzgar: Kanada Orman Yangını Hava İndeksi (FWI) sistemindeki ISI'nin rüzgar
#         fonksiyonu f(W) = exp(0.05039 · W[km/s])  (Van Wagner 1987).
#         20 km/s → ×2.7, 35 km/s → ×5.8
# Eğim:   "yokuş yukarı her ~10° eğimde yayılma hızı yaklaşık iki katına çıkar"
#         (McArthur) → exp(0.0693 · θ). Kural ~20°'ye kadar geçerli; üstü sabitlenir.
# Toplam: rüzgar × eğim çarpanı en fazla YAYILMA_CARPANI_TAVANI (ekstrem durumda
#         iki etkinin çarpımı fiziksel olmayan hızlar üretmesin diye).
RUZGAR_KATSAYI = 0.05039
EGIM_KATSAYI = 0.0693
EGIM_ETKI_TAVANI_DERECE = 20.0
YAYILMA_CARPANI_TAVANI = 10.0


def ruzgar_carpani(ruzgar_hizi):
    return math.exp(RUZGAR_KATSAYI * max(ruzgar_hizi, 0))


def egim_carpani(egim_derece):
    return math.exp(EGIM_KATSAYI * min(max(egim_derece, 0), EGIM_ETKI_TAVANI_DERECE))


def yayilma_carpani(ruzgar_hizi, egim_derece, ruzgar_yonu_egime_uyumlu):
    """Durgun hava + düz araziye göre baş (head) yayılma hızının kaç katı olduğu.
    Rüzgar yokuş yukarı esiyorsa iki etki tam çarpılır; esmiyorsa yangın yine de
    yokuş yukarı tırmanır ama baş yönü rüzgar yönündedir → eğim etkisi kısmi (karekök)."""
    e = egim_carpani(egim_derece)
    if not ruzgar_yonu_egime_uyumlu:
        e = math.sqrt(e)
    return min(ruzgar_carpani(ruzgar_hizi) * e, YAYILMA_CARPANI_TAVANI)


def yayilma_hizi_belirle(ruzgar_hizi, egim_derece, ruzgar_yonu_egime_uyumlu):
    """Rüzgar yönü eğimin yokuş yukarı yönüyle örtüşüyorsa yayılma hızlanır.

    v2 (Ay 4): Eski toplamsal puanda (rüzgar·0.6 + eğim·0.4) düz arazide "hızlı"
    sonucu için ~100 km/s rüzgar gerekiyordu. Artık çarpımsal model:
      10 km/s, düz        → ×1.7 → yavas
      20 km/s, düz        → ×2.7 → orta
      40 km/s, düz        → ×7.5 → hizli
      20 km/s, 18° yokuş yukarı + rüzgar aynı yönde → ×9.5 → hizli
    """
    carpan = yayilma_carpani(ruzgar_hizi, egim_derece, ruzgar_yonu_egime_uyumlu)
    if carpan < 2.5:
        return "yavas"
    elif carpan < 6.0:
        return "orta"
    return "hizli"


def egim_cezasi(egim_derece):
    """[ESKİ — Hafta 3 notebook'u için korunuyor] A* maliyetine eklenen sabit ceza.
    Yeni rota motoru (rota.py) eğimi hız ve güvenlik çarpanı olarak kullanır."""
    if egim_derece < 10:
        return 0
    elif egim_derece < 20:
        return 5
    elif egim_derece < 30:
        return 15
    return 30


def cost_hesapla(risk, yayilma_riski, mesafe, oncelik, zaman, erisilebilirlik, egim_derece):
    """[ESKİ — Hafta 3 notebook'u için korunuyor, yeni kodda kullanmayın]
    Cost = Risk + Yayılım Riski + Mesafe − Öncelik + Zaman + Erişilebilirlik + Eğim Cezası

    Sorunları (Ay 4'te rota.py ile çözüldü):
      * "− Öncelik" maliyeti negatif yapabilir → A*/Dijkstra doğruluğu bozulur.
        Öncelik bir YOLUN değil HEDEFİN özelliği; tahliye.py hedef seçiminde kullanır.
      * Farklı birimler toplanıyor (risk 0-1, mesafe km, ceza 0-30).
      * Mesafe ve zaman aynı şeyi iki kez sayıyor.
    Yeni model: maliyet = seyahat_süresi × (1 + tehdit + risk + eğim güvenlik payı)."""
    return (
        risk + yayilma_riski + mesafe
        - oncelik + zaman + erisilebilirlik
        + egim_cezasi(egim_derece)
    )


def bolge_oncelik_belirle(lat, lon, kritik_alanlar, maks_mesafe_metre=None):
    """/bolgeler endpoint'i için tek çağrıda gerçek öncelik skoru.

    en_yakin_kritik_alan() + oncelik_skoru()'nu sarmalar; backend tarafında
    sabit bir varsayım (örn. oncelik = 0.7) yazmak yerine bunu kullanın.

    kritik_alanlar: [{"lat":.., "lon":.., "tip":"hastane"|"okul"|"huzurevi"|"koy", ...}, ...]
    maks_mesafe_metre: verilirse, en yakın kritik alan bu mesafeden uzaksa
        (örn. tenha bir bölgede yangın) varsayılan öncelik döner — hastane/okul
        yakınında olmayan bir noktayı yanlışlıkla "hastane önceliğiyle" etiketlemez.

    Döner: (oncelik_skoru, en_yakin_alan | None, mesafe_metre | None)
    kritik_alanlar boşsa veya hiç eşleşme yoksa: (0.5, None, None) — nötr varsayılan.
    """
    alan, mesafe = en_yakin_kritik_alan(lat, lon, kritik_alanlar)
    if alan is None:
        return 0.5, None, None
    if maks_mesafe_metre is not None and mesafe > maks_mesafe_metre:
        return 0.5, None, mesafe
    return oncelik_skoru(alan["tip"]), alan, mesafe


# ---------------------------------------------------------------------------
# Hafta 1 — OSM'den kritik alan çekme (network I/O)
# ---------------------------------------------------------------------------
# Not: hesaplamalar.py'nin geri kalanı saf fonksiyonlardır; bu iki fonksiyon
# istisna çünkü Esma'nın backend'inin kritik alan listesini nereden alacağını
# ayrı ayrı yazmasına gerek kalmasın diye buraya taşındı (Hafta 1 notebook'ta
# test edilen sorgunun aynısı).

_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
_OVERPASS_HEADERS = {"User-Agent": "AtesKesProject/1.0 (Biz Teknopark on kuluçka)"}
_OSM_TIP_ESLEME = {"hospital": "hastane", "school": "okul", "nursing_home": "huzurevi", "village": "koy"}


def osm_kritik_alanlari_cek(il_adi="Muğla", limit=30, deneme_sayisi=4):
    """Overpass API'den hastane/okul/huzurevi/köy noktalarını çeker.

    Genel Overpass sunucusu zaman zaman 504 (gateway timeout) dönebiliyor;
    bu yüzden birkaç deneme yapılıyor. Sonuç çeşitlilik için tiplere göre
    sırayla dağıtılır (hepsi aynı tip olmasın diye).

    Döner: [{"isim":.., "tip":"hastane"|"okul"|"huzurevi"|"koy", "lat":.., "lon":..}, ...]
    """
    import time
    import requests

    sorgu = f"""
    [out:json][timeout:60];
    area["name"="{il_adi}"]["admin_level"="4"]->.aranan;
    (
      node["amenity"="hospital"](area.aranan);
      node["amenity"="school"](area.aranan);
      node["amenity"="nursing_home"](area.aranan);
      node["place"="village"](area.aranan);
    );
    out center;
    """
    son_hata = None
    for deneme in range(deneme_sayisi):
        try:
            r = requests.post(_OVERPASS_URL, data={"data": sorgu}, headers=_OVERPASS_HEADERS, timeout=90)
            r.raise_for_status()
            break
        except requests.exceptions.HTTPError as e:
            son_hata = e
            time.sleep(5)
    else:
        raise son_hata

    elemanlar = r.json()["elements"]
    tip_gruplari = {}
    for e in elemanlar:
        tip = e["tags"].get("amenity") or e["tags"].get("place")
        tip_tr = _OSM_TIP_ESLEME.get(tip, tip)
        tip_gruplari.setdefault(tip_tr, []).append({
            "isim": e["tags"].get("name", "isimsiz"),
            "tip": tip_tr,
            "lat": e["lat"],
            "lon": e["lon"],
        })

    sonuc = []
    tur_listeleri = list(tip_gruplari.values())
    i = 0
    while len(sonuc) < limit and any(tur_listeleri):
        tur = tur_listeleri[i % len(tur_listeleri)]
        if tur:
            sonuc.append(tur.pop(0))
        i += 1
        if i > limit * 10:
            break
    return sonuc[:limit]
