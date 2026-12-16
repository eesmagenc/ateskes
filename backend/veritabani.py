"""AteşKes — SQLite veri katmanı.

Ay 1 · Hafta 2: şema (Esma) + CRUD fonksiyonları (Sudenur).
Ay 2 · Hafta 6: şema genişletildi — kaynak, tespit zamanı, güven, son görülme, veri sürümü (Esma).
Ay 2 · Hafta 7: yükseklik önbelleği (coğrafya sabit → bir kez çek, sakla) (Esma).
Ay 3 · Hafta 12: model sonuçları tablosu (Esma).
Ay 4 · Hafta 15-16: kritik alan önbelleği, izlenen rotalar (Esma).

Eski bir `veriler.db` açıldığında eksik sütunlar otomatik eklenir (göç / migration);
veri kaybı olmaz. `bolge_ekle / bolge_getir / tum_bolgeleri_getir / bolge_sil`
fonksiyonlarının imzaları Ay 1'deki ile aynıdır.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone

from ayarlar import ayarlar

# Sütun sırasını TEK bir yerde tanımlıyoruz. CREATE TABLE, INSERT ve SELECT bu listeyi
# kullanır — "7. ve 8. değeri ters mi yazdım" tarzı hatalar imkânsız.
SUTUNLAR = [
    "bolge_id", "lat", "lon",
    "risk_skoru", "oncelik_skoru", "tahliye_skoru",
    "yangin_yonu_derece", "yayilma_hizi",
    "yukseklik_metre", "egim_derece", "egim_yonu",
    "sicaklik", "nem", "ruzgar_hizi",
    "guncelleme_zamani",
    # --- Ay 2 · Hafta 6 ---
    "kaynak", "tespit_zamani", "guven", "frp", "son_gorulme_zamani", "veri_surumu",
    "kaynak_hatasi",  # VERI_STANDARDI §4: alan alınamadıysa null + hangi servisin hatası
]
SUTUN_TIPLERI = {
    "bolge_id": "TEXT PRIMARY KEY", "lat": "REAL", "lon": "REAL",
    "risk_skoru": "REAL", "oncelik_skoru": "REAL", "tahliye_skoru": "REAL",
    "yangin_yonu_derece": "REAL", "yayilma_hizi": "TEXT",
    "yukseklik_metre": "REAL", "egim_derece": "REAL", "egim_yonu": "TEXT",
    "sicaklik": "REAL", "nem": "REAL", "ruzgar_hizi": "REAL",
    "guncelleme_zamani": "TEXT",
    "kaynak": "TEXT", "tespit_zamani": "TEXT", "guven": "TEXT", "frp": "REAL",
    "son_gorulme_zamani": "TEXT", "veri_surumu": "TEXT", "kaynak_hatasi": "TEXT",
}

_EK_TABLOLAR = """
CREATE TABLE IF NOT EXISTS yukseklik_onbellek (
    anahtar TEXT PRIMARY KEY,          -- "lat,lon" 5 ondalık
    lat REAL, lon REAL,
    merkez REAL, kuzey REAL, guney REAL, dogu REAL, bati REAL,
    kaynak TEXT, zaman TEXT
);
CREATE TABLE IF NOT EXISTS kaynak_kayitlari (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    calistirma_id TEXT, kaynak TEXT, baslangic TEXT, sure_ms REAL,
    durum TEXT, kayit_sayisi INTEGER, mesaj TEXT
);
CREATE TABLE IF NOT EXISTS kritik_alanlar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    isim TEXT, tip TEXT, lat REAL, lon REAL, kaynak TEXT, guncelleme TEXT
);
CREATE TABLE IF NOT EXISTS meta_bilgi (
    anahtar TEXT PRIMARY KEY, deger TEXT, zaman TEXT
);
CREATE TABLE IF NOT EXISTS model_sonuclari (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zaman TEXT, tur TEXT, lat REAL, lon REAL, hedef_zaman TEXT,
    yontem TEXT, model_surumu TEXT, veri_surumu TEXT, sure_ms REAL,
    istek_json TEXT, sonuc_json TEXT
);
CREATE INDEX IF NOT EXISTS ix_model_sonuclari_zaman ON model_sonuclari(zaman);
CREATE TABLE IF NOT EXISTS izlenen_rotalar (
    id TEXT PRIMARY KEY, olusturma TEXT, guncelleme TEXT,
    profil TEXT, bas_lat REAL, bas_lon REAL, hedef_lat REAL, hedef_lon REAL,
    tehdit_kaynagi TEXT, tehdit_surumu TEXT, dugumler_json TEXT, koordinatlar_json TEXT,
    durum TEXT, neden TEXT, ozet_json TEXT
);
"""

_hazir_yollar: set[str] = set()
_sema_kilidi = threading.Lock()


def simdi_iso(ms: bool = False) -> str:
    """UTC, ISO 8601, 'Z' son ekli (VERI_STANDARDI.md §2).
    ms=True: milisaniyeli (pipeline tarama zamanları; aynı saniyedeki iki tarama ayırt edilsin diye).
    Aynı alanda iki biçim karıştırılmaz, çünkü karşılaştırma metin olarak yapılır."""
    d = datetime.now(timezone.utc)
    if ms:
        return d.strftime("%Y-%m-%dT%H:%M:%S.") + f"{d.microsecond // 1000:03d}Z"
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def iso_oku(deger: str | None) -> datetime | None:
    """ISO metni UTC datetime'a çevirir. Eski (saat dilimsiz) kayıtlar UTC kabul edilir."""
    if not deger:
        return None
    try:
        d = datetime.fromisoformat(str(deger).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _sema_hazirla(conn: sqlite3.Connection):
    sutun_tanimi = ",\n    ".join(f"{s} {SUTUN_TIPLERI[s]}" for s in SUTUNLAR)
    conn.execute(f"CREATE TABLE IF NOT EXISTS bolgeler (\n    {sutun_tanimi}\n)")
    # Göç: eski veritabanında olmayan sütunları ekle
    mevcut = {r[1] for r in conn.execute("PRAGMA table_info(bolgeler)")}
    for s in SUTUNLAR:
        if s not in mevcut:
            conn.execute(f"ALTER TABLE bolgeler ADD COLUMN {s} {SUTUN_TIPLERI[s].replace(' PRIMARY KEY', '')}")
    conn.executescript(_EK_TABLOLAR)
    conn.commit()


def veritabani_baglan(yol: str | None = None) -> sqlite3.Connection:
    yol = yol or ayarlar().db_yolu
    conn = sqlite3.connect(yol, timeout=15)
    if yol not in _hazir_yollar:
        with _sema_kilidi:
            if yol not in _hazir_yollar:
                try:
                    conn.execute("PRAGMA journal_mode=WAL")  # okuma ve yazma birbirini bloklamasın
                except sqlite3.DatabaseError:
                    pass
                _sema_hazirla(conn)
                _hazir_yollar.add(yol)
    return conn


def _satir_sozluk(row) -> dict:
    return dict(zip(SUTUNLAR, row))


_SECIM = ", ".join(SUTUNLAR)


# ---------------------------------------------------------------------------
# CRUD — bolgeler (Sudenur'un Ay 1 imzaları korunuyor)
# ---------------------------------------------------------------------------
def bolge_ekle(baglanti, bolge: dict):
    """CREATE + UPDATE (bolge_id zaten varsa üzerine yazar)."""
    yer_tutucular = ", ".join(["?"] * len(SUTUNLAR))
    baglanti.execute(
        f"INSERT OR REPLACE INTO bolgeler ({_SECIM}) VALUES ({yer_tutucular})",
        tuple(bolge.get(sutun) for sutun in SUTUNLAR),
    )
    baglanti.commit()


def bolge_getir(baglanti, bolge_id: str):
    """READ — tek bölge. Yoksa None döner."""
    row = baglanti.execute(f"SELECT {_SECIM} FROM bolgeler WHERE bolge_id = ?", (bolge_id,)).fetchone()
    return _satir_sozluk(row) if row else None


def tum_bolgeleri_getir(baglanti):
    """READ — hepsi. Her satırı isimli sözlük (dict) olarak döner."""
    rows = baglanti.execute(f"SELECT {_SECIM} FROM bolgeler").fetchall()
    return [_satir_sozluk(r) for r in rows]


def bolge_sil(baglanti, bolge_id: str):
    """DELETE"""
    baglanti.execute("DELETE FROM bolgeler WHERE bolge_id = ?", (bolge_id,))
    baglanti.commit()


def son_gorulen_bolgeler(baglanti, en_erken_iso: str) -> list[dict]:
    """son_gorulme_zamani >= en_erken olan (yani son FIRMS taramalarında görülen) bölgeler.
    Tespit zamanına göre en yeni önce."""
    rows = baglanti.execute(
        f"SELECT {_SECIM} FROM bolgeler WHERE son_gorulme_zamani >= ? "
        "ORDER BY tespit_zamani DESC, risk_skoru DESC", (en_erken_iso,)).fetchall()
    return [_satir_sozluk(r) for r in rows]


def en_son_gorulme(baglanti) -> str | None:
    row = baglanti.execute("SELECT MAX(son_gorulme_zamani) FROM bolgeler").fetchone()
    return row[0] if row else None


# ---------------------------------------------------------------------------
# Yükseklik önbelleği (Hafta 7)
# ---------------------------------------------------------------------------
def _yk_anahtar(lat: float, lon: float) -> str:
    return f"{lat:.5f},{lon:.5f}"


def yukseklik_onbellekten(baglanti, lat: float, lon: float) -> dict | None:
    row = baglanti.execute(
        "SELECT merkez, kuzey, guney, dogu, bati, kaynak FROM yukseklik_onbellek WHERE anahtar = ?",
        (_yk_anahtar(lat, lon),)).fetchone()
    if row is None:
        return None
    return {"merkez": row[0], "kuzey": row[1], "guney": row[2], "dogu": row[3], "bati": row[4], "kaynak": row[5]}


def yukseklik_onbellege(baglanti, lat: float, lon: float, y: dict, kaynak: str):
    baglanti.execute(
        "INSERT OR REPLACE INTO yukseklik_onbellek VALUES (?,?,?,?,?,?,?,?,?,?)",
        (_yk_anahtar(lat, lon), lat, lon, y["merkez"], y["kuzey"], y["guney"], y["dogu"], y["bati"],
         kaynak, simdi_iso()))
    baglanti.commit()


def yukseklik_onbellek_sayisi(baglanti) -> int:
    return baglanti.execute("SELECT COUNT(*) FROM yukseklik_onbellek").fetchone()[0]


# ---------------------------------------------------------------------------
# Kaynak çalıştırma kayıtları (Hafta 6/8 — pipeline izlenebilirliği)
# ---------------------------------------------------------------------------
def kaynak_kaydi_ekle(baglanti, calistirma_id: str, kaynak: str, baslangic: str, sure_ms: float,
                      durum: str, kayit_sayisi: int = 0, mesaj: str = ""):
    baglanti.execute(
        "INSERT INTO kaynak_kayitlari (calistirma_id, kaynak, baslangic, sure_ms, durum, kayit_sayisi, mesaj) "
        "VALUES (?,?,?,?,?,?,?)", (calistirma_id, kaynak, baslangic, round(sure_ms, 1), durum, kayit_sayisi, mesaj))
    baglanti.commit()


def son_kaynak_kayitlari(baglanti, limit: int = 30) -> list[dict]:
    rows = baglanti.execute(
        "SELECT calistirma_id, kaynak, baslangic, sure_ms, durum, kayit_sayisi, mesaj "
        "FROM kaynak_kayitlari ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    ad = ["calistirma_id", "kaynak", "baslangic", "sure_ms", "durum", "kayit_sayisi", "mesaj"]
    return [dict(zip(ad, r)) for r in rows]


# ---------------------------------------------------------------------------
# Anahtar-değer meta bilgisi
# ---------------------------------------------------------------------------
def meta_yaz(baglanti, anahtar: str, deger):
    baglanti.execute("INSERT OR REPLACE INTO meta_bilgi VALUES (?,?,?)",
                     (anahtar, json.dumps(deger, ensure_ascii=False), simdi_iso()))
    baglanti.commit()


def meta_oku(baglanti, anahtar: str, varsayilan=None):
    row = baglanti.execute("SELECT deger FROM meta_bilgi WHERE anahtar = ?", (anahtar,)).fetchone()
    if row is None:
        return varsayilan
    try:
        return json.loads(row[0])
    except (TypeError, ValueError):
        return varsayilan


# ---------------------------------------------------------------------------
# Kritik alanlar (Hafta 15 — cache/güncelleme stratejisi)
# ---------------------------------------------------------------------------
def kritik_alanlari_yaz(baglanti, alanlar: list[dict], kaynak: str):
    zaman = simdi_iso()
    baglanti.execute("DELETE FROM kritik_alanlar")
    baglanti.executemany(
        "INSERT INTO kritik_alanlar (isim, tip, lat, lon, kaynak, guncelleme) VALUES (?,?,?,?,?,?)",
        [(a.get("isim", "isimsiz"), a["tip"], a["lat"], a["lon"], kaynak, zaman) for a in alanlar])
    baglanti.commit()
    meta_yaz(baglanti, "kritik_alan_guncelleme", {"zaman": zaman, "kaynak": kaynak, "sayi": len(alanlar)})


def kritik_alanlari_oku(baglanti) -> list[dict]:
    rows = baglanti.execute("SELECT isim, tip, lat, lon, kaynak FROM kritik_alanlar").fetchall()
    return [{"isim": r[0], "tip": r[1], "lat": r[2], "lon": r[3], "kaynak": r[4]} for r in rows]


# ---------------------------------------------------------------------------
# Model sonuçları (Ay 3 · Hafta 12: "Gerekli model sonuçlarını DB'ye kaydet")
# ---------------------------------------------------------------------------
def model_sonucu_kaydet(baglanti, tur: str, lat: float, lon: float, hedef_zaman: str | None, yontem: str | None,
                        model_surumu: str | None, veri_surumu: str | None, sure_ms: float, istek: dict, sonuc: dict) -> int:
    cur = baglanti.execute(
        "INSERT INTO model_sonuclari (zaman, tur, lat, lon, hedef_zaman, yontem, model_surumu, veri_surumu, "
        "sure_ms, istek_json, sonuc_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (simdi_iso(), tur, lat, lon, hedef_zaman, yontem, model_surumu, veri_surumu, round(sure_ms, 1),
         json.dumps(istek, ensure_ascii=False, default=str), json.dumps(sonuc, ensure_ascii=False, default=str)))
    baglanti.commit()
    return cur.lastrowid


def model_sonuclari_getir(baglanti, tur: str | None = None, limit: int = 50) -> list[dict]:
    sorgu = ("SELECT id, zaman, tur, lat, lon, hedef_zaman, yontem, model_surumu, veri_surumu, sure_ms, sonuc_json "
             "FROM model_sonuclari")
    parametre: tuple = ()
    if tur:
        sorgu += " WHERE tur = ?"
        parametre = (tur,)
    sorgu += " ORDER BY id DESC LIMIT ?"
    rows = baglanti.execute(sorgu, parametre + (limit,)).fetchall()
    ad = ["id", "zaman", "tur", "lat", "lon", "hedef_zaman", "yontem", "model_surumu", "veri_surumu", "sure_ms"]
    return [dict(zip(ad, r[:-1])) | {"sonuc": json.loads(r[-1])} for r in rows]


# ---------------------------------------------------------------------------
# İzlenen rotalar (Ay 4 · Hafta 16: "risk güncellendiğinde rotanın yeniden hesaplanması")
# ---------------------------------------------------------------------------
_ROTA_SUTUNLARI = ["id", "olusturma", "guncelleme", "profil", "bas_lat", "bas_lon", "hedef_lat", "hedef_lon",
                   "tehdit_kaynagi", "tehdit_surumu", "dugumler_json", "koordinatlar_json", "durum", "neden", "ozet_json"]


def izlenen_rota_yaz(baglanti, kayit: dict):
    baglanti.execute(
        f"INSERT OR REPLACE INTO izlenen_rotalar ({', '.join(_ROTA_SUTUNLARI)}) VALUES ({', '.join('?' * len(_ROTA_SUTUNLARI))})",
        tuple(kayit.get(s) for s in _ROTA_SUTUNLARI))
    baglanti.commit()


def izlenen_rota_getir(baglanti, rota_id: str) -> dict | None:
    row = baglanti.execute(f"SELECT {', '.join(_ROTA_SUTUNLARI)} FROM izlenen_rotalar WHERE id = ?",
                           (rota_id,)).fetchone()
    return dict(zip(_ROTA_SUTUNLARI, row)) if row else None


def izlenen_rotalari_listele(baglanti, limit: int = 50) -> list[dict]:
    rows = baglanti.execute(f"SELECT {', '.join(_ROTA_SUTUNLARI)} FROM izlenen_rotalar "
                            "ORDER BY guncelleme DESC LIMIT ?", (limit,)).fetchall()
    return [dict(zip(_ROTA_SUTUNLARI, r)) for r in rows]


def izlenen_rota_sil(baglanti, rota_id: str) -> bool:
    cur = baglanti.execute("DELETE FROM izlenen_rotalar WHERE id = ?", (rota_id,))
    baglanti.commit()
    return cur.rowcount > 0
