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
    let yanginPoligonu = null, itfaiyeIzi = null, itfaiyeIsareti = null;
    const tahliyeAraclari = [];
    const alanIsaretleri = [];

    function temizle() {
      durdur();
      katman.clearLayers();
      model = null;
      zaman = 0;
      yanginPoligonu = itfaiyeIzi = itfaiyeIsareti = null;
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

      // Katmanları oluştur
      if (model.profil1) {
        yanginPoligonu = L.polygon([], {
          color: "#ff6b2c", weight: 2, opacity: 0.95, fillColor: "#ff4d1a", fillOpacity: 0.32,
          className: "sim-yangin", interactive: false
        }).addTo(katman);
      }
      if (model.mudahale) {
        itfaiyeIzi = L.polyline([], { color: "#a5f3fc", weight: 6, opacity: 0.55, interactive: false }).addTo(katman);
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

    function yaricap(i) {
      const r1 = model.profil1[i];
      if (zaman <= 60) return r1 * (zaman / 60);
      const r3 = model.profil3 ? model.profil3[i] : r1;
      return r1 + (r3 - r1) * Math.min((zaman - 60) / 120, 1);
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
      // Yangın alanı
      if (yanginPoligonu) {
        const noktalar = [];
        if (zaman > 0.5) {
          for (let i = 0; i < YON_SAYISI; i++) {
            const a = (i / YON_SAYISI) * 2 * Math.PI, r = yaricap(i);
            noktalar.push(model.projeksiyon.geri(Math.sin(a) * r, Math.cos(a) * r));
          }
        }
        yanginPoligonu.setLatLngs(noktalar);
      }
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
        yanginVar: !!yanginPoligonu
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
