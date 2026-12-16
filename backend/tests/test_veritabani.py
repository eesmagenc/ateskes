"""Ay 1 · Hafta 2 CRUD fonksiyonları (Sudenur) — eski test_veritabani.py betiğinin pytest hali."""
import veritabani as vt


def test_crud(temiz_db):
    conn = vt.veritabani_baglan()
    ornek = {"bolge_id": "test_bolge_01", "lat": 37.2153, "lon": 28.3636, "risk_skoru": 0.75,
             "oncelik_skoru": 0.68, "tahliye_skoru": 0.55, "yangin_yonu_derece": 45, "yayilma_hizi": "orta",
             "yukseklik_metre": 340, "egim_derece": 18.5, "guncelleme_zamani": "2026-08-14T12:00:00Z"}
    vt.bolge_ekle(conn, ornek)
    assert vt.bolge_getir(conn, "test_bolge_01")["egim_derece"] == 18.5
    vt.bolge_ekle(conn, {**ornek, "risk_skoru": 0.9})  # INSERT OR REPLACE → güncelleme
    assert [b["risk_skoru"] for b in vt.tum_bolgeleri_getir(conn)] == [0.9]
    vt.bolge_sil(conn, "test_bolge_01")
    assert vt.bolge_getir(conn, "test_bolge_01") is None
    conn.close()


def test_meta_ve_kaynak_kaydi(temiz_db):
    conn = vt.veritabani_baglan()
    vt.meta_yaz(conn, "x", {"a": 1})
    assert vt.meta_oku(conn, "x") == {"a": 1} and vt.meta_oku(conn, "yok", 5) == 5
    vt.kaynak_kaydi_ekle(conn, "c1", "firms", vt.simdi_iso(), 12.3, "basarili", 4)
    assert vt.son_kaynak_kayitlari(conn)[0]["kayit_sayisi"] == 4
    conn.close()
