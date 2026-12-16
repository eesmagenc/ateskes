"""AteşKes — Dış veri kaynakları (Ay 2 · Hafta 5: her kaynak ayrı servis modülü).

| Modül        | Kaynak                                   | Ne verir                                  |
|--------------|------------------------------------------|-------------------------------------------|
| firms.py     | NASA FIRMS (VIIRS S-NPP NRT)             | Aktif yangın noktaları                    |
| meteo.py     | Open-Meteo Forecast                      | Anlık sıcaklık, nem, rüzgar hızı/yönü     |
| yukseklik.py | Pilot DEM → Open-Topo-Data → Open-Elevation | 5 noktalı yükseklik (eğim hesabı için)  |
| osm.py       | OpenStreetMap / Overpass (+ pilot kopya) | Yol segmentleri, kritik alanlar           |

Hepsi `http_istemci.istek()` üzerinden çağrı yapar (timeout, retry, hız sınırı, log, ham kayıt)
ve kaynak kullanılamazsa `http_istemci.KaynakHatasi` fırlatır. Yedeğe düşme kararı
çağıran tarafta (pipeline.py, main.py) verilir.
"""
