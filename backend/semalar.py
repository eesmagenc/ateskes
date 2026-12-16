"""AteşKes — API giriş/çıkış şemaları (Ay 3 · Hafta 9, Ay 5 · Hafta 17, Ay 6 · Hafta 21).

Esma. Pydantic modelleri hem doğrulama yapar hem Swagger'daki (/docs) sözleşmeyi üretir.
Alan adları VERI_STANDARDI.md'ye uyar (Türkçe, snake_case, birim son eki).

Sözleşme kuralı (v1, donduruldu): mevcut alanlar silinmez ve yeniden adlandırılmaz;
yeni alanlar yalnızca isteğe bağlı (optional) olarak eklenir.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# ---------------------------------------------------------------------------
# Ortak
# ---------------------------------------------------------------------------
class HataGovdesi(BaseModel):
    kod: str = Field(examples=["GECERSIZ_GIRDI"])
    mesaj: str
    detay: object | None = None


class HataYaniti(BaseModel):
    hata: HataGovdesi
    istek_id: str | None = None


HATA_YANITLARI = {
    400: {"model": HataYaniti, "description": "Geçersiz istek"},
    404: {"model": HataYaniti, "description": "Bulunamadı"},
    422: {"model": HataYaniti, "description": "Girdi doğrulama hatası"},
    503: {"model": HataYaniti, "description": "Servis geçici olarak kullanılamıyor"},
}


class YanitMeta(BaseModel):
    """Her v1 yanıtında aynı yapıda üst bilgi."""
    api_surumu: str
    veri_surumu: str
    yanit_zamani: str = Field(description="UTC ISO 8601")
    hesaplama_ms: float | None = None


# ---------------------------------------------------------------------------
# /bolgeler
# ---------------------------------------------------------------------------
class Bolge(BaseModel):
    """Ortak veri sözleşmesi (Ay 1 §1.2) + Ay 2 ek alanları."""
    model_config = ConfigDict(extra="allow")

    bolge_id: str = Field(examples=["nokta_36.85312_28.24411"])
    lat: float
    lon: float
    risk_skoru: float | None = Field(None, ge=0, le=1, description="Kural tabanlı risk (0-1)")
    oncelik_skoru: float | None = Field(None, ge=0, le=1)
    tahliye_skoru: float | None = Field(None, ge=0, le=1, description="risk × öncelik")
    yangin_yonu_derece: float | None = Field(None, description="Rüzgarın GELDİĞİ yön (meteorolojik, derece)")
    yayilma_hizi: Literal["yavas", "orta", "hizli"] | None = None
    yukseklik_metre: float | None = None
    egim_derece: float | None = None
    egim_yonu: str | None = Field(None, description="Yokuş yukarı yön: 8 yön veya 'duz'")
    sicaklik: float | None = Field(None, description="°C")
    nem: float | None = Field(None, description="%")
    ruzgar_hizi: float | None = Field(None, description="km/s")
    guncelleme_zamani: str | None = Field(None, description="UTC ISO 8601")
    kaynak: str | None = None
    tespit_zamani: str | None = Field(None, description="Uydu tespit zamanı, UTC ISO 8601")
    guven: str | None = Field(None, description="dusuk | nominal | yuksek | bilinmiyor")
    frp: float | None = Field(None, description="Yangın radyatif gücü (MW)")
    son_gorulme_zamani: str | None = None
    veri_surumu: str | None = None
    kaynak_hatasi: str | None = Field(None, description="Alınamayan alanların kaynağı (null = hepsi alındı)")
    acq_date: str | None = Field(None, description="Ay 1 uyumluluğu: FIRMS tarih alanı")
    confidence: str | None = Field(None, description="Ay 1 uyumluluğu: FIRMS ham güven değeri")


class BolgelerMeta(YanitMeta):
    kaynak_durumu: Literal["taze", "yenilendi", "onbellek", "ornek_veri", "bos"] = Field(
        description="taze: son güncelleme süresi dolmamış · yenilendi: bu istekte dış servislerden çekildi · "
                    "onbellek: dış servis hatası, son bilinen veri · ornek_veri: arşiv örneği (canlı değil) · bos")
    son_guncelleme: str | None = None
    uyari: str | None = None


class BolgelerYaniti(BaseModel):
    toplam_nokta: int
    veri: list[Bolge]
    meta: BolgelerMeta


# ---------------------------------------------------------------------------
# Model servisleri (Ay 3)
# ---------------------------------------------------------------------------
def _zaman_dogrula(v: datetime) -> datetime:
    if v.tzinfo is None:
        raise ValueError("zaman_damgasi saat dilimi içermeli (ör. 2026-08-14T12:00:00Z veya +03:00)")
    return v.astimezone(timezone.utc)


class RiskIstegi(BaseModel):
    """Hafta 10: model girdilerinde zaman damgası ZORUNLU."""
    lat: float = Field(ge=-90, le=90, examples=[37.03])
    lon: float = Field(ge=-180, le=180, examples=[28.35])
    zaman_damgasi: datetime = Field(description="Tahminin geçerli olduğu an (saat dilimli ISO 8601). "
                                                "Model bugün ve yarın için tahmin üretir.",
                                    examples=["2026-08-14T12:00:00+03:00"])
    sicaklik: float | None = Field(None, ge=-30, le=55, description="°C — verilmezse canlı hava kullanılır")
    nem: float | None = Field(None, ge=0, le=100, description="%")
    ruzgar_hizi: float | None = Field(None, ge=0, le=150, description="km/s")
    egim_derece: float | None = Field(None, ge=0, le=90)
    kaydet: bool = Field(True, description="Sonuç model_sonuclari tablosuna yazılsın mı")

    _z = field_validator("zaman_damgasi")(_zaman_dogrula)


class YayilimIstegi(BaseModel):
    lat: float = Field(ge=-90, le=90, examples=[36.876])
    lon: float = Field(ge=-180, le=180, examples=[28.232])
    zaman_damgasi: datetime = Field(examples=["2026-08-14T12:00:00Z"])
    ruzgar_hizi: float = Field(ge=0, le=150, description="km/s", examples=[35])
    ruzgar_yonu: float = Field(ge=0, le=360, description="Rüzgarın GELDİĞİ yön (derece)", examples=[315])
    sicaklik: float = Field(ge=-30, le=55, examples=[38])
    nem: float = Field(ge=0, le=100, examples=[18])
    egim_derece: float | None = Field(None, ge=0, le=90, description="Verilmezse pilot DEM'den (varsa)")
    yukari_yon_derece: float | None = Field(None, ge=0, le=360, description="Yokuş yukarı pusula açısı")
    ufuk_saat: list[float] = Field([1.0, 3.0], description="Tahmini çevre hangi saatler için (en çok 4 değer, ≤12 sa)")
    kaydet: bool = True

    _z = field_validator("zaman_damgasi")(_zaman_dogrula)

    @field_validator("ufuk_saat")
    @classmethod
    def _ufuk(cls, v):
        if not v or len(v) > 4 or any(not (0 < s <= 12) for s in v):
            raise ValueError("ufuk_saat: 1-4 değer, her biri 0-12 saat arası")
        return sorted(v)


class ModelMeta(YanitMeta):
    model_surumu: str | None
    model_olusturma: str | None
    yontem: str | None = Field(None, description="model_v1 | kural_v2 | yayilim_v2 | yok")
    kayit_id: int | None = Field(None, description="model_sonuclari tablosundaki kayıt")


class ModelYaniti(BaseModel):
    istek: dict
    sonuc: dict
    meta: ModelMeta


# ---------------------------------------------------------------------------
# Dinamik rota (Ay 4 · Hafta 16)
# ---------------------------------------------------------------------------
class RotaIzlemeIstegi(BaseModel):
    bas_lat: float = Field(examples=[36.8616])
    bas_lon: float = Field(examples=[28.2451])
    hedef_lat: float = Field(examples=[36.8704])
    hedef_lon: float = Field(examples=[28.2679])
    profil: Literal["itfaiye", "tahliye"] = "itfaiye"
    senaryo: str | None = Field(None, description="Boşsa canlı veri (DB'deki FIRMS noktaları)",
                                examples=["yuksek_risk"])


class TehditDegisikligi(BaseModel):
    senaryo: str | None = Field(None, description="Yeni tehdit durumu. Boşsa canlı veri.",
                                examples=["dinamik_ruzgar_donusu"])
