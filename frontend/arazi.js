// AteşKes — Arazi (yükseklik / eğim) katmanı
//
// Veri kaynağı: AWS Terrain Tiles (terrarium) — Sultan'ın data-processing/dem.py
// ile aynı kaynak ve yöntem. Türkiye için kaynağı SRTM 30 m; anahtar gerekmez,
// tarayıcıdan doğrudan okunabilir (CORS açık).
//   yükseklik = (R * 256 + G + B / 256) - 32768   [metre]
// Eğim, dem.py'deki gibi merkezi farkla hesaplanır:
//   eğim = atan(|∇z|)   [derece]
// Zoom 12'de piksel ≈ 30 m (Muğla'da) — SRTM'nin kendi çözünürlüğü. Daha
// yüksek zoom'da yeni bilgi olmadığı için karolar 12'den büyütülerek çizilir.

const Arazi = (() => {
  const KARO_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
  const EKVATOR_M_PER_PX_Z0 = 156543.03392;
  const KARO = 256;
  const DEM_ZOOM = 12;

  // Eşikler rota motorundaki eğim cezası sınıflarıyla aynı (10° / 20° / 30°).
  // Risk renkleriyle karışmasın diye mor tonlar; koyu altlık haritada
  // dik arazi daha açık/parlak görünsün diye açıklık eğimle artıyor.
  const SINIFLAR = [
    { min: 30, renk: [233, 213, 255], alfa: 0.80, etiket: "≥ 30° — çok dik" },
    { min: 20, renk: [168, 85, 247], alfa: 0.60, etiket: "20–30° — dik" },
    { min: 10, renk: [91, 33, 182], alfa: 0.45, etiket: "10–20° — orta" }
  ];

  const onbellek = new Map(); // "z/x/y" -> Promise<{ yukseklik, egim }>

  function karoEnlemi(z, y) {
    // Karonun ortasındaki enlem (piksel boyutu için yeterince hassas)
    const n = Math.PI - 2 * Math.PI * (y + 0.5) / 2 ** z;
    return Math.atan(Math.sinh(n)) * 180 / Math.PI;
  }

  function resimYukle(url) {
    return new Promise((coz, reddet) => {
      const img = new Image();
      img.crossOrigin = "anonymous";
      img.onload = () => coz(img);
      img.onerror = () => reddet(new Error("Yükseklik karosu yüklenemedi"));
      img.src = url;
    });
  }

  async function karoCoz(z, x, y) {
    const img = await resimYukle(KARO_URL.replace("{z}", z).replace("{x}", x).replace("{y}", y));
    const tuval = document.createElement("canvas");
    tuval.width = tuval.height = KARO;
    const ctx = tuval.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0);
    const px = ctx.getImageData(0, 0, KARO, KARO).data;

    const yukseklik = new Float32Array(KARO * KARO);
    for (let i = 0; i < KARO * KARO; i++) {
      yukseklik[i] = px[i * 4] * 256 + px[i * 4 + 1] + px[i * 4 + 2] / 256 - 32768;
    }

    // Merkezi fark; karo kenarında tek taraflı fark
    const pikselM = EKVATOR_M_PER_PX_Z0 * Math.cos(karoEnlemi(z, y) * Math.PI / 180) / 2 ** z;
    const egim = new Float32Array(KARO * KARO);
    for (let r = 0; r < KARO; r++) {
      const r0 = Math.max(r - 1, 0), r1 = Math.min(r + 1, KARO - 1);
      for (let c = 0; c < KARO; c++) {
        const c0 = Math.max(c - 1, 0), c1 = Math.min(c + 1, KARO - 1);
        const dzx = (yukseklik[r * KARO + c1] - yukseklik[r * KARO + c0]) / ((c1 - c0) * pikselM);
        const dzy = (yukseklik[r1 * KARO + c] - yukseklik[r0 * KARO + c]) / ((r1 - r0) * pikselM);
        egim[r * KARO + c] = Math.atan(Math.hypot(dzx, dzy)) * 180 / Math.PI;
      }
    }
    return { yukseklik, egim };
  }

  function karoGetir(z, x, y) {
    const anahtar = `${z}/${x}/${y}`;
    if (!onbellek.has(anahtar)) {
      const soz = karoCoz(z, x, y);
      soz.catch(() => onbellek.delete(anahtar)); // başarısızsa sonra tekrar denensin
      onbellek.set(anahtar, soz);
    }
    return onbellek.get(anahtar);
  }

  function sinif(egim) {
    return SINIFLAR.find(s => egim >= s.min) || null;
  }

  // Eğim rasterı: her karo tuvale sınıf rengiyle boyanır.
  const EgimKatmani = L.GridLayer.extend({
    createTile(koord, bitti) {
      const tuval = document.createElement("canvas");
      tuval.width = tuval.height = KARO;
      karoGetir(koord.z, koord.x, koord.y).then(({ egim }) => {
        const ctx = tuval.getContext("2d");
        const resim = ctx.createImageData(KARO, KARO);
        for (let i = 0; i < egim.length; i++) {
          const s = sinif(egim[i]);
          if (!s) continue;
          resim.data[i * 4] = s.renk[0];
          resim.data[i * 4 + 1] = s.renk[1];
          resim.data[i * 4 + 2] = s.renk[2];
          resim.data[i * 4 + 3] = Math.round(s.alfa * 255);
        }
        ctx.putImageData(resim, 0, 0);
        bitti(null, tuval);
      }).catch(hata => bitti(hata, tuval));
      return tuval;
    }
  });

  // Bir noktanın yüksekliği ve eğimi (DEM_ZOOM karosundan, en yakın piksel)
  async function noktaBilgisi(lat, lon) {
    const n = 2 ** DEM_ZOOM;
    const gx = (lon + 180) / 360 * n * KARO;
    const enlemRad = lat * Math.PI / 180;
    const gy = (1 - Math.log(Math.tan(enlemRad) + 1 / Math.cos(enlemRad)) / Math.PI) / 2 * n * KARO;
    const x = Math.floor(gx / KARO), y = Math.floor(gy / KARO);
    const c = Math.min(Math.floor(gx - x * KARO), KARO - 1);
    const r = Math.min(Math.floor(gy - y * KARO), KARO - 1);
    const { yukseklik, egim } = await karoGetir(DEM_ZOOM, x, y);
    return {
      yukseklik: Math.round(yukseklik[r * KARO + c]),
      egim: Math.round(egim[r * KARO + c] * 10) / 10
    };
  }

  return {
    SINIFLAR,
    katmanOlustur: (secenekler = {}) => new EgimKatmani({
      minNativeZoom: 10,
      maxNativeZoom: DEM_ZOOM,
      opacity: 1,
      attribution: "Yükseklik: AWS Terrain Tiles (SRTM)",
      ...secenekler
    }),
    noktaBilgisi
  };
})();
