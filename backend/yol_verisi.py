"""Ay 1 · Hafta 3 uyumluluk katmanı.

Yol verisi Ay 4 · Hafta 13'te `kaynaklar/osm.py` modülüne taşındı (retry, hız sınırı,
pilot kopya yedeği, Sultan'ın yol sınıfı normalizasyonu). Bu dosya yalnızca eski
`yol_verisi_cek(bbox)` çağrısı kırılmasın diye duruyor.
"""
import logging

from http_istemci import KaynakHatasi
from kaynaklar import osm

logger = logging.getLogger("ateskes.yollar")


def yol_verisi_cek(bbox, limit=150):
    """bbox: (min_lat, min_lon, max_lat, max_lon). Overpass olmazsa pilot kopya; o da yoksa []."""
    try:
        return osm.yollar_overpass(bbox, limit)
    except KaynakHatasi as e:
        logger.error("Overpass yol verisi alınamadı (bbox=%s): %s", bbox, e)
        pilot = osm.pilot_bbox()
        if pilot and osm.bbox_kesisir(bbox, pilot):
            return osm.yollar_pilottan(bbox, limit)
        return []
