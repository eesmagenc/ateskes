// AteşKes — Senaryo simülasyonu (zaman çizelgesi animasyonu)
//
// Seçili senaryonun verisinden, tek bir zaman ekseninde (0–180 dk):
//   - Yangın alanı: Sultan'ın 1 ve 3 saatlik tahmini çevreleri arasında büyür.
//     Her çevre, yangın noktasından 72 yönde "yarıçap" olarak örneklenir;
//     0–60 dk: 1 saatlik çevre noktadan büyür, 60–180 dk: 1 sa → 3 sa arası doğrusal.
//   - İtfaiye: müdahale rotası boyunca sure_dk sürede ilerler.
//   - Tahliye araçları: hazirlik_dk dolunca yola çıkar, tahliye_dk sürede varır.
//   - Kritik alanlar: yangın varmadan tahliye bittiyse "tahliye edildi" (yeşil),
//     yangın önce ulaştıysa "yangın ulaştı" (kırmızı).
// Hesaplar yalnızca senaryo verisini kullanır; animasyon bir görselleştirmedir.

const Simulasyon = (() => {
  const SURE_DK = 180;
  const YON_SAYISI = 72;
  const DK_PER_SN = { 1: 10, 2: 20, 4: 40 }; // 1× hızda 180 dk = 18 sn

  // --- yerel metrik koordinatlar (küçük alan için eşdikdörtgen yaklaşım) ---
  function projeksiyon(merkez) {
    const kx = 111320 * Math.cos(merkez.lat * Math.PI / 180), ky = 110540;
    return {
      ileri: (lat, lon) => [(lon - merkez.lng) * kx, (lat - merkez.lat) * ky],
      geri: (x, y) => L.latLng(merkez.lat + y / ky, merkez.lng + x / kx)
    };
  }

  // Yangın noktasından her yöne, çevre poligonunun en uzak kesişimi (m)
  function yaricapProfili(halka, merkez) {
    const p = projeksiyon(merkez);
    const noktalar = halka.map(([lon, lat]) => p.ileri(lat, lon));
    const profil = new Float64Array(YON_SAYISI);
    for (let i = 0; i < YON_SAYISI; i++) {
      const a = (i / YON_SAYISI) * 2 * Math.PI;
      const dx = Math.sin(a), dy = Math.cos(a); // 0 = kuzey
      let enUzak = 0;
      for (let j = 0; j < noktalar.length - 1; j++) {
        const [x1, y1] = noktalar[j], [x2, y2] = noktalar[j + 1];
        const ex = x2 - x1, ey = y2 - y1;
        const pay = dx * ey - dy * ex;
        if (Math.abs(pay) < 1e-9) continue;
        const t = (x1 * ey - y1 * ex) / pay;        // ışın boyunca mesafe
        const u = (x1 * dy - y1 * dx) / pay;        // kenar üzerindeki oran
        if (t > 0 && u >= 0 && u <= 1) enUzak = Math.max(enUzak, t);
      }
      profil[i] = enUzak;
    }
    return profil;
  }

  // LineString boyunca kümülatif uzunluk; oran → konum
  function cizgiHazirla(koordinatlar) {
    const noktalar = koordinatlar.map(([lon, lat]) => L.latLng(lat, lon));
    const kum = [0];
    for (let i = 1; i < noktalar.length; i++) kum.push(kum[i - 1] + noktalar[i - 1].distanceTo(noktalar[i]));
    const toplam = kum[kum.length - 1] || 1;
    return {
      noktalar,
      konum(oran) {
        const hedef = Math.min(Math.max(oran, 0), 1) * toplam;
        let i = 1;
        while (i < kum.length - 1 && kum[i] < hedef) i++;
        const parca = kum[i] - kum[i - 1] || 1;
        const r = (hedef - kum[i - 1]) / parca;
        const a = noktalar[i - 1], b = noktalar[i];
        return L.latLng(a.lat + (b.lat - a.lat) * r, a.lng + (b.lng - a.lng) * r);
      },
      // Başlangıçtan bu orana kadar olan kısım (geçilen yol)
      parca(oran) {
        const hedef = Math.min(Math.max(oran, 0), 1) * toplam;
        const sonuc = [noktalar[0]];
        for (let i = 1; i < noktalar.length && kum[i] < hedef; i++) sonuc.push(noktalar[i]);
        sonuc.push(this.konum(oran));
        return sonuc;
      }
    };
  }

  // --- Gerçekçi yangın: hücre ızgarası + tuval (canvas) çizimi ---
  // Her hücrenin tutuşma zamanı (dk), Sultan'ın 1 ve 3 saatlik çevrelerinden
  // türetilir; kenarlar doğal görünsün diye yumuşak bir pürüz eklenir.
  // Denizdeki hücreler (DEM yüksekliği ≤ 0) yanmaz.
  const IZGARA = 120;
  const CEPHE_DK = 14;    // alev cephesinin kalınlığı (dk) — bu süre içinde tutuşanlar "alev"
  const KOR_DK = 25;      // yanmış alanda korların sönme süresi (dk)

  function karma(i, j) {
    const x = Math.sin(i * 12.9898 + j * 78.233) * 43758.5453;
    return x - Math.floor(x);
  }

  // Düzgün (komşu hücrelerde benzer) pürüz: [-1, 1]
  function puruz(i, j, faz) {
    return (Math.sin(i * 0.33 + faz[0]) + Math.sin(j * 0.29 + faz[1]) + Math.sin((i + j) * 0.19 + faz[2]) +
      Math.sin((i - j) * 0.41 + faz[3]) * 0.6) / 3.6;
  }

  function profilDegeri(profil, aci) {
    const k = ((aci / (2 * Math.PI)) * YON_SAYISI + YON_SAYISI) % YON_SAYISI;
    const a = Math.floor(k), b = (a + 1) % YON_SAYISI, r = k - a;
    return profil[a] * (1 - r) + profil[b] * r;
  }

  async function yanginIzgarasiHazirla(merkez, profil1, profil3) {
    const p = projeksiyon(merkez);
    let rMax = 0;
    for (let i = 0; i < YON_SAYISI; i++) rMax = Math.max(rMax, profil1[i], profil3 ? profil3[i] : 0);
    if (!rMax) return null;
    const yarim = rMax * 1.12, adim = (2 * yarim) / IZGARA;
    const faz = [karma(1, 2) * 6.28, karma(3, 4) * 6.28, karma(5, 6) * 6.28, karma(7, 8) * 6.28];
    const n = IZGARA * IZGARA;
    const tutusma = new Float32Array(n).fill(Infinity);
    const tohum = new Float32Array(n);
    const konumlar = [];
    for (let i = 0; i < IZGARA; i++) {
      for (let j = 0; j < IZGARA; j++) {
        const x = -yarim + (j + 0.5) * adim, y = yarim - (i + 0.5) * adim;
        const d = Math.hypot(x, y), aci = Math.atan2(x, y);
        const r1 = profilDegeri(profil1, aci), r3 = profil3 ? profilDegeri(profil3, aci) : r1;
        let t = Infinity;
        if (d <= r1) t = 60 * (d / (r1 || 1));
        else if (r3 > r1 && d <= r3) t = 60 + 120 * ((d - r1) / (r3 - r1));
        const k = i * IZGARA + j;
        tohum[k] = karma(i, j);
        if (t !== Infinity) tutusma[k] = Math.max(0, t * (1 + 0.16 * puruz(i, j, faz) + 0.06 * (tohum[k] - 0.5)));
        konumlar.push(p.geri(x, y));
      }
    }
    // Deniz maskesi: yükseklik verisi (SRTM) ≤ 0 m olan hücreler yanmaz
    try {
      const yukseklikler = await Promise.all(konumlar.map((ll, k) =>
        tutusma[k] === Infinity ? null : Arazi.noktaBilgisi(ll.lat, ll.lng).then(r => r.yukseklik, () => 1)));
      yukseklikler.forEach((h, k) => { if (h !== null && h <= 0) tutusma[k] = Infinity; });
    } catch {
      // yükseklik verisi alınamazsa maske uygulanmaz
    }
    const solUst = p.geri(-yarim, yarim), sagUst = p.geri(yarim, yarim), solAlt = p.geri(-yarim, -yarim);
    return { tutusma, tohum, solUst, sagUst, solAlt };
  }

  // Yangını çizen tuval katmanı (kendi panesinde, rota/çevre çizgilerinin altında)
  const YanginTuvali = L.Layer.extend({
    onAdd(map) {
      this._map = map;
      if (!map.getPane("simYangin")) {
        map.createPane("simYangin");
        map.getPane("simYangin").style.zIndex = 390; // overlayPane (400) altında
        map.getPane("simYangin").style.pointerEvents = "none";
      }
      this._tuval = L.DomUtil.create("canvas", "sim-yangin-tuval");
      map.getPane("simYangin").appendChild(this._tuval);
      map.on("moveend resize zoomend", this._yerlestir, this);
      map.on("zoomstart", this._gizle, this);
      this._yerlestir();
    },
    onRemove(map) {
      map.off("moveend resize zoomend", this._yerlestir, this);
      map.off("zoomstart", this._gizle, this);
      L.DomUtil.remove(this._tuval);
    },
    _gizle() { this._tuval.style.visibility = "hidden"; },
    _yerlestir() {
      const boyut = this._map.getSize();
      this._tuval.width = boyut.x;
      this._tuval.height = boyut.y;
      L.DomUtil.setPosition(this._tuval, this._map.containerPointToLayerPoint([0, 0]));
      this._tuval.style.visibility = "visible";
      this.ciz();
    },
    ciz() {
      if (this._tuval && this.cizici) this.cizici(this._tuval.getContext("2d"), this._map, this._tuval);
    }
  });

  function ikon(sinif, html = "", boyut = 22) {
    return L.divIcon({ className: "", iconSize: [boyut, boyut], iconAnchor: [boyut / 2, boyut / 2], html: `<div class="${sinif}">${html}</div>` });
  }

  function olustur(map, { degisince } = {}) {
    const katman = L.layerGroup();
    const azaltilmisHareket = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let model = null;   // hazırlanan senaryo verisi
    let zaman = 0;      // dk
    let hiz = 1;
    let oynuyor = false;
    let sonKare = null;
    let kareId = null;

    // Çizim nesneleri (her karede güncellenir)
    let itfaiyeIzi = null, itfaiyeIsareti = null;
    const yanginTuvali = new YanginTuvali();
    let yanginIzgarasi = null;
    let hazirlikNo = 0;
    const tahliyeAraclari = [];
    const alanIsaretleri = [];

    // Her karede yangını çiz: kömürleşmiş alan → sönen korlar → alev cephesi → duman
    yanginTuvali.cizici = (ctx, map, tuval) => {
      ctx.clearRect(0, 0, tuval.width, tuval.height);
      const iz = yanginIzgarasi;
      if (!iz || zaman <= 0.5) return;
      const o = map.latLngToContainerPoint(iz.solUst);
      const sag = map.latLngToContainerPoint(iz.sagUst), alt = map.latLngToContainerPoint(iz.solAlt);
      const vx = { x: (sag.x - o.x) / IZGARA, y: (sag.y - o.y) / IZGARA };
      const vy = { x: (alt.x - o.x) / IZGARA, y: (alt.y - o.y) / IZGARA };
      const hucre = Math.max(Math.hypot(vx.x, vx.y), 1) + 1;
      const simdi = performance.now();
      const titresim = oynuyor && !azaltilmisHareket;
      let cepheX = 0, cepheY = 0, cepheSayi = 0;

      // Hücre renkleri ızgara çözünürlüğünde iki görüntüye yazılır (tüm yangın + yalnız
      // alev cephesi); sonra haritaya yumuşatılarak büyütülür → piksel/kare görünmez.
      if (!iz.tum) {
        iz.tum = Object.assign(document.createElement("canvas"), { width: IZGARA, height: IZGARA });
        iz.cephe = Object.assign(document.createElement("canvas"), { width: IZGARA, height: IZGARA });
      }
      const tumVeri = new ImageData(IZGARA, IZGARA), cepheVeri = new ImageData(IZGARA, IZGARA);
      const yaz = (veri, k, r, g, b, a) => { const q = k * 4; veri.data[q] = r; veri.data[q + 1] = g; veri.data[q + 2] = b; veri.data[q + 3] = a; };

      for (let i = 0; i < IZGARA; i++) {
        for (let j = 0; j < IZGARA; j++) {
          const k = i * IZGARA + j, t = iz.tutusma[k];
          if (t > zaman) continue;
          const yas = zaman - t, h = iz.tohum[k];
          if (yas < CEPHE_DK) {
            // Alev cephesi: yeni tutuşan sarı-beyaz → turuncu → koyu kırmızı
            const f = yas / CEPHE_DK;
            const parlak = titresim ? 0.8 + 0.2 * Math.sin(simdi / 110 + h * 40) : 0.92;
            const r = 255, g = Math.round(205 - 150 * f), b = Math.round(80 - 70 * f);
            const a = Math.round(255 * (0.95 - 0.3 * f) * parlak);
            yaz(tumVeri, k, r, g, b, a);
            yaz(cepheVeri, k, r, g, b, a);
            cepheX += j; cepheY += i; cepheSayi++;
          } else {
            // Yanmış alan: koyu kömür; yalnız seyrek korlar kısa süre parlar
            const kor = Math.max(0, 1 - (yas - CEPHE_DK) / KOR_DK);
            if (h > 0.82 && kor > 0) yaz(tumVeri, k, Math.round(70 + 110 * kor), Math.round(22 + 18 * kor), 10, Math.round(255 * (0.7 + 0.2 * kor)));
            else yaz(tumVeri, k, Math.round(20 + 25 * kor), Math.round(14 + 8 * kor), 11, Math.round(255 * 0.72));
          }
        }
      }
      iz.tum.getContext("2d").putImageData(tumVeri, 0, 0);
      iz.cephe.getContext("2d").putImageData(cepheVeri, 0, 0);

      // Izgaradan haritaya afin dönüşüm (hücre → ekran pikseli), yumuşatma açık
      ctx.save();
      ctx.setTransform(vx.x, vx.y, vy.x, vy.y, o.x, o.y);
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(iz.tum, 0, 0);
      // Alev parıltısı: cephe bulanık ve "toplanan ışık" kipiyle bir kez daha
      ctx.globalCompositeOperation = "lighter";
      ctx.filter = `blur(${Math.max(2, hucre * 1.6)}px)`;
      ctx.globalAlpha = 0.85;
      ctx.drawImage(iz.cephe, 0, 0);
      ctx.restore();

      // Duman: alev cephesinden rüzgar yönüne sürüklenen yumuşak bulutlar
      if (cepheSayi > 0 && model?.dumanYonu != null) {
        const gj = cepheX / cepheSayi, gi = cepheY / cepheSayi;
        const merkez = { x: o.x + gj * vx.x + gi * vy.x, y: o.y + gj * vx.y + gi * vy.y };
        const aci = model.dumanYonu * Math.PI / 180;
        const yon = { x: Math.sin(aci), y: -Math.cos(aci) };
        const olcek = hucre * IZGARA * 0.12;
        for (let n = 0; n < 7; n++) {
          const kayma = (titresim ? (simdi / 40) % (olcek * 0.9) : 0) + n * olcek * 0.9;
          const cx = merkez.x + yon.x * kayma + Math.sin(n * 2.1) * olcek * 0.25;
          const cy = merkez.y + yon.y * kayma + Math.cos(n * 1.7) * olcek * 0.25;
          const yaricap = olcek * (0.55 + n * 0.22);
          const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, yaricap);
          const a = 0.16 * (1 - n / 8) * Math.min(zaman / 20, 1);
          g.addColorStop(0, `rgba(170,170,175,${a})`);
          g.addColorStop(1, "rgba(170,170,175,0)");
          ctx.fillStyle = g;
          ctx.beginPath();
          ctx.arc(cx, cy, yaricap, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    };

    function temizle() {
      durdur();
      katman.clearLayers();
      model = null;
      zaman = 0;
      yanginIzgarasi = null;
      itfaiyeIzi = itfaiyeIsareti = null;
      tahliyeAraclari.length = 0;
      alanIsaretleri.length = 0;
    }

    function hazirla(aktif) {
      temizle();
      if (!aktif) { bildir(); return; }
      const f = aktif.geojson.features;
      const yangin = f.find(x => x.properties.katman === "yangin");
      const cevreler = f.filter(x => x.properties.katman === "tahmini_cevre");
      const merkez = yangin
        ? L.latLng(yangin.geometry.coordinates[1], yangin.geometry.coordinates[0])
        : (cevreler.length ? L.geoJSON(cevreler[0]).getBounds().getCenter() : null);

      const profil = saat => {
        const c = cevreler.find(x => x.properties.saat === saat);
        return c && merkez ? yaricapProfili(c.geometry.coordinates[0], merkez) : null;
      };

      const mudahale = f.find(x => x.properties.katman === "rota_mudahale");
      const tahliyeRotalari = f.filter(x => x.properties.katman === "rota_tahliye")
        .map(x => ({ ...cizgiHazirla(x.geometry.coordinates), ozellik: x.properties }));
      const kritikler = f.filter(x => x.properties.katman === "kritik_alan" && x.properties.durum !== "IZLE")
        .map(x => ({ p: x.properties, latlng: L.latLng(x.geometry.coordinates[1], x.geometry.coordinates[0]) }));

      // Tahliye rotasını, başlangıcı alana en yakın olan kritik alanla eşleştir
      kritikler.forEach(k => {
        let en = null, enM = 800;
        tahliyeRotalari.forEach(r => { const d = r.noktalar[0].distanceTo(k.latlng); if (d < enM) { en = r; enM = d; } });
        k.rota = en;
      });

      model = {
        merkez,
        projeksiyon: merkez ? projeksiyon(merkez) : null,
        profil1: profil(1),
        profil3: profil(3),
        mudahale: mudahale ? { ...cizgiHazirla(mudahale.geometry.coordinates), sure: mudahale.properties.sure_dk, istasyon: mudahale.properties.istasyon } : null,
        kritikler
      };

      // Gerçekçi yangın ızgarası (yükseklik verisi geldikçe hazır olur)
      if (model.profil1) {
        yanginTuvali.addTo(katman);
        const no = ++hazirlikNo;
        const yangin0 = f.find(x => x.properties.katman === "yangin")?.properties || {};
        model.dumanYonu = yangin0.ruzgar_yonu != null ? (yangin0.ruzgar_yonu + 180) % 360 : (yangin0.bas_yonu ?? 0);
        yanginIzgarasiHazirla(merkez, model.profil1, model.profil3).then(iz => {
          if (no !== hazirlikNo) return; // bu arada başka senaryo seçildi
          yanginIzgarasi = iz;
          yanginTuvali.ciz();
        });
      }
      if (model.mudahale) {
        itfaiyeIzi = L.polyline([], { color: "#a5f3fc", weight: 3, opacity: 0.6, interactive: false }).addTo(katman);
        itfaiyeIsareti = L.marker(model.mudahale.noktalar[0], { icon: ikon("sim-itfaiye", "🚒", 26), keyboard: false, zIndexOffset: 1500 })
          .bindTooltip("", { direction: "top", offset: [0, -14], className: "senaryo-tooltip" })
          .addTo(katman);
      }
      model.kritikler.forEach(k => {
        const isaret = L.marker(k.latlng, { icon: ikon("sim-alan", "", 26), keyboard: false, interactive: false, zIndexOffset: 900 }).addTo(katman);
        alanIsaretleri.push({ k, isaret, durum: null });
        if (k.rota) {
          const arac = L.marker(k.rota.noktalar[0], { icon: ikon("sim-arac", "", 12), keyboard: false, interactive: false, opacity: 0 }).addTo(katman);
          tahliyeAraclari.push({ k, arac });
        }
      });
      ciz();
    }

    function alanDurumu(p) {
      const varis = p.yangin_varis_dk ?? Infinity;
      const bitis = (p.hazirlik_dk ?? 0) + (p.tahliye_dk ?? 0);
      if (bitis <= varis && zaman >= bitis) return "tahliye";
      if (zaman >= varis) return "ulasti";
      if (zaman >= (p.hazirlik_dk ?? 0)) return "yolda";
      return "bekliyor";
    }

    function ciz() {
      if (!model) return;
      // Yangın alanı (tuval)
      yanginTuvali.ciz();
      // İtfaiye
      if (model.mudahale && itfaiyeIsareti) {
        const oran = model.mudahale.sure ? zaman / model.mudahale.sure : 1;
        itfaiyeIsareti.setLatLng(model.mudahale.konum(oran));
        itfaiyeIzi.setLatLngs(oran > 0 ? model.mudahale.parca(oran) : []);
        const kalan = Math.max(Math.ceil(model.mudahale.sure - zaman), 0);
        itfaiyeIsareti.setTooltipContent(kalan > 0 ? `${model.mudahale.istasyon || "İtfaiye"} · varışa ~${kalan} dk` : `${model.mudahale.istasyon || "İtfaiye"} · müdahale noktasında`);
      }
      // Tahliye araçları
      tahliyeAraclari.forEach(({ k, arac }) => {
        const bas = k.p.hazirlik_dk ?? 0, sure = k.p.tahliye_dk || 1;
        const oran = (zaman - bas) / sure;
        arac.setLatLng(k.rota.konum(oran));
        arac.setOpacity(oran > 0 && oran < 1 ? 1 : 0);
      });
      // Kritik alanlar
      alanIsaretleri.forEach(a => {
        const durum = alanDurumu(a.k.p);
        if (durum === a.durum) return;
        a.durum = durum;
        a.isaret.setIcon(ikon(`sim-alan ${durum}`, durum === "tahliye" ? "✓" : durum === "ulasti" ? "!" : "", 26));
      });
      bildir();
    }

    function ozet() {
      if (!model) return null;
      const sayim = { tahliye: 0, ulasti: 0, yolda: 0, bekliyor: 0 };
      alanIsaretleri.forEach(a => { sayim[a.durum || "bekliyor"]++; });
      return {
        zaman, hiz, oynuyor, sure: SURE_DK, sayim,
        alanSayisi: alanIsaretleri.length,
        itfaiyeKalan: model.mudahale ? Math.max(Math.ceil(model.mudahale.sure - zaman), 0) : null,
        yanginVar: !!model.profil1
      };
    }

    function bildir() {
      if (degisince) degisince(ozet());
    }

    function kare(simdi) {
      if (!oynuyor) return;
      if (sonKare != null) {
        zaman = Math.min(zaman + ((simdi - sonKare) / 1000) * DK_PER_SN[hiz], SURE_DK);
        ciz();
      }
      sonKare = simdi;
      if (zaman >= SURE_DK) { durdur(); return; }
      kareId = requestAnimationFrame(kare);
    }

    function oynat() {
      if (!model) return;
      if (zaman >= SURE_DK) zaman = 0;
      oynuyor = true;
      sonKare = null;
      if (azaltilmisHareket) {
        // Hareket azaltma tercihinde sürekli animasyon yerine 10 dakikalık adımlar
        const adim = () => {
          if (!oynuyor) return;
          zaman = Math.min(zaman + 10, SURE_DK);
          ciz();
          if (zaman >= SURE_DK) durdur(); else kareId = setTimeout(adim, 900 / hiz);
        };
        adim();
      } else {
        kareId = requestAnimationFrame(kare);
      }
      bildir();
    }

    function durdur() {
      oynuyor = false;
      if (kareId != null) { cancelAnimationFrame(kareId); clearTimeout(kareId); }
      kareId = null;
      bildir();
    }

    return {
      katman,
      hazirla,
      oynat,
      durdur,
      zamanAyarla(dk) { zaman = Math.min(Math.max(dk, 0), SURE_DK); ciz(); },
      hizAyarla(h) { hiz = h; bildir(); },
      ozet,
      SURE_DK
    };
  }

  return { olustur };
})();
