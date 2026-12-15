"""AteşKes — Sultan'ın tüm veri/model hattını sırayla çalıştırır (Ay 6 · Hafta 21).

    python calistir.py            # önbellekteki verilerle her şeyi yeniden üretir
    python calistir.py --hizli    # ağ gerektiren adımları (veri seti, canlı servis testi) atlar

Adımlar ve ürettikleri:
  1. pilot_veri_hazirla.py   → veri/pilot_marmaris/ (DEM, yol ağı, kritik tesisler, arazi örtüsü) — var olanı atlar
  2. veri_seti.py            → veri/model/veri_seti.csv.gz (Muğla 2019-2024 hücre-gün)
  3. veri_kalitesi.py        → veri/model/veri_kalitesi_raporu.md
  4. egim_karsilastirma.py   → veri/model/egim_karsilastirma.md
  5. model_egitimi.py        → modeller/risk_model_v1.joblib + .json, veri/model/model_raporu.md
  6. senaryolar.py           → veri/senaryolar/ (4 pilot senaryo GeoJSON/JSON + özet + duyarlılık)
  7. dogrulama.py            → veri/model/dogrulama_raporu.md
  8. pytest tests/
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

KLASOR = os.path.dirname(os.path.abspath(__file__))

ADIMLAR = [
    ("Pilot veri (Marmaris)", ["pilot_veri_hazirla.py"], True),
    ("Model veri seti", ["veri_seti.py"], True),
    ("Veri kalitesi raporu", ["veri_kalitesi.py"], False),
    ("Eğim karşılaştırması", ["egim_karsilastirma.py"], False),
    ("Model eğitimi ve değerlendirme", ["model_egitimi.py"], False),
    ("Pilot senaryolar", ["senaryolar.py"], False),
    ("Final doğrulama", ["dogrulama.py"], True),
    ("Testler", ["-m", "pytest", "-q", "tests"], False),
]


def main():
    hizli = "--hizli" in sys.argv
    ortam = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    toplam = time.time()
    for ad, komut, ag in ADIMLAR:
        if hizli and ag:
            print(f"[atlandı] {ad}")
            continue
        print(f"\n=== {ad} ===", flush=True)
        t0 = time.time()
        r = subprocess.run([sys.executable, *komut], cwd=KLASOR, env=ortam)
        if r.returncode != 0:
            print(f"!!! {ad} başarısız (çıkış {r.returncode}); sonraki adımlar çalıştırılmadı.")
            sys.exit(r.returncode)
        print(f"--- {ad}: {time.time() - t0:.1f} sn")
    print(f"\nTamam ({time.time() - toplam:.0f} sn).")


if __name__ == "__main__":
    main()
