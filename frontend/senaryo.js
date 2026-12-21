// AteşKes — Pilot senaryolar (Marmaris)
//
// Sultan'ın tekrarlanabilir demo senaryoları (/senaryolar) ve her senaryonun
// GeoJSON sonucu (/senaryolar/{id}). properties.katman alanına göre çizilir:
//   yangin                    → yangın noktası + baş (en hızlı) yayılma yönü
//   tahmini_cevre(_kotu)      → 1 / 3 saatlik tahmini yayılım alanı (kötü durum: %35 hızlı)
//   kritik_alan               → tahliye önceliği olan alanlar (ACIL / HAZIRLIK / IZLE)
//   rota_mudahale             → itfaiyenin önerilen müdahale rotası
//   rota_en_kisa_reddedilen   → klasik en kısa rota (neden reddedildiği açıklanır)
//   rota_tahliye              → kritik alanlardan toplanma alanına tahliye rotaları
//
// Bu modül veriyi çeker, katmanları çizer ve senaryo panelini doldurur.
// Hangi katmanın haritada olduğunu app.js (Katmanlar paneli) yönetir.

const Senaryo = (() => {
  const DURUM = {
    ACIL: { renk: "#ef4444", etiket: "Acil", yaricap: 7 },
    HAZIRLIK: { renk: "#f59e0b", etiket: "Hazırlık", yaricap: 5.5 },
    IZLE: { renk: "#64748b", etiket: "İzle", yaricap: 3.5 }
  };
  const TIP_ADI = {
    hastane: "Hastane", huzurevi: "Huzurevi", okul: "Okul", saglik_ocagi: "Sağlık ocağı",
    kamp: "Kamp alanı", otel: "Otel", koy: "Köy", mahalle: "Mahalle", tarim_alani: "Tarım alanı"
  };
  const ROTA_STILI = {
    rota_mudahale: { renk: "#22d3ee", kalinlik: 2.2, etiket: "Müdahale rotası (önerilen)" },
    rota_en_kisa_reddedilen: { renk: "#f87171", kalinlik: 1.3, kesikli: "4 5", etiket: "En kısa rota (reddedildi)" },
    rota_tahliye: { renk: "#4ade80", kalinlik: 1.3, kesikli: "2 4", etiket: "Tahliye rotası" }
  };

  // Dinamik senaryoların temel ("önce") senaryosu. senaryolar.py'de "temel"
  // alanında tanımlı ama /senaryolar yanıtında yok, bu yüzden burada tutuluyor.
  const DINAMIK_TEMEL = { dinamik_ruzgar_donusu: "yuksek_risk" };
  const CANLI_ID = "canli";

  // /tehdit-izgarasi'nin tahmini çevreleri [[lon, lat], ...] halkaları listesi
  function cevreOzellikleri(halkalar, saat, katman = "tahmini_cevre") {
    return (halkalar || []).filter(h => h && h.length > 2).map(h => ({
      type: "Feature",
      geometry: { type: "Polygon", coordinates: [h[0][0] === h[h.length - 1][0] && h[0][1] === h[h.length - 1][1] ? h : [...h, h[0]]] },
      properties: { katman, saat }
    }));
  }

  function alanAnahtari(p) {
    return `${p.isim}|${p.tip}|${(+p.lat).toFixed(5)}|${(+p.lon).toFixed(5)}`;
  }

  // Önce / sonra karşılaştırması (Sultan'ın senaryolar.py'deki dinamik raporuyla aynı mantık)
  function degisimHesapla(once, sonra) {
    const onceAlanlar = new Map(once.kritikler.map(k => [alanAnahtari(k), k]));
    const alanlar = sonra.kritikler
      .filter(k => onceAlanlar.has(alanAnahtari(k)) && onceAlanlar.get(alanAnahtari(k)).durum !== k.durum)
      .map(k => ({ ...k, onceki_durum: onceAlanlar.get(alanAnahtari(k)).durum }));
    const onceYangin = once.yanginlar[0] || {};
    const sonraYangin = sonra.yanginlar.find(y => y.ad === onceYangin.ad) || sonra.yanginlar[0] || {};
    const onceAdlar = new Set(once.yanginlar.map(y => y.ad));
    return {
      alanlar,
      ruzgar: {
        once: { hiz: onceYangin.ruzgar_hizi, yon: onceYangin.ruzgar_yonu },
        sonra: { hiz: sonraYangin.ruzgar_hizi, yon: sonraYangin.ruzgar_yonu }
      },
      yeniYanginlar: sonra.yanginlar.filter(y => !onceAdlar.has(y.ad)),
      mudahale: { once: once.mudahale, sonra: sonra.mudahale },
      sayim: { once: once.sayim, sonra: sonra.sayim }
    };
  }

  function alanAdi(p) {
    const tip = TIP_ADI[p.tip] || p.tip || "Alan";
    return p.isim && p.isim !== "isimsiz" ? p.isim : `${tip} (isimsiz)`;
  }

  // Yarım değerleri sıfırdan uzağa yuvarla (-1.5 → -2), backend metinleriyle tutarlı olsun
  function dk(deger) {
    return deger == null ? "—" : `${Math.sign(deger) * Math.round(Math.abs(deger))} dk`;
  }

  function km(metre) {
    return metre == null ? "—" : `${(metre / 1000).toFixed(1)} km`;
  }

  // Senaryonun GeoJSON'undan panelde gösterilecek özet
  function ozetCikar(geojson) {
    const ozellikler = geojson.features.map(f => f.properties);
    const kritikler = geojson.features
      .filter(f => f.properties.katman === "kritik_alan")
      .map(f => f.properties)
      .sort((a, b) => (a.sira ?? 1e9) - (b.sira ?? 1e9));
    const sayim = { ACIL: 0, HAZIRLIK: 0, IZLE: 0 };
    kritikler.forEach(k => { if (k.durum in sayim) sayim[k.durum]++; });
    return {
      yanginlar: ozellikler.filter(p => p.katman === "yangin"),
      mudahale: ozellikler.find(p => p.katman === "rota_mudahale") || null,
      reddedilen: ozellikler.find(p => p.katman === "rota_en_kisa_reddedilen") || null,
      kritikler,
      sayim
    };
  }

  function olustur(map, { degisince } = {}) {
    const katmanlar = {
      tehdit: L.heatLayer([], {  // /tehdit-izgarasi — yangının yayılım tehdidi (0-1)
        radius: 18, blur: 22, maxZoom: 15, max: 1, minOpacity: 0.05,
        gradient: { 0.15: "#fde68a", 0.4: "#fb923c", 0.7: "#ef4444", 1: "#7f1d1d" }
      }),
      yayilim: L.layerGroup(),   // yangın + tahmini yayılım alanı + itfaiyeler
      kritik: L.layerGroup(),    // kritik alanlar
      rotalar: L.layerGroup()    // müdahale / reddedilen / tahliye rotaları
    };
    const kritikMarkerlari = new Map(); // sira -> { marker, durum } (listeden tıklama ve filtre için)
    const tahliyeRotalari = [];         // { katman, bas: LatLng } — popup açılınca ilgili rota vurgulanır
    let gorunenDurumlar = new Set(Object.keys(DURUM));
    let liste = null;
    let pilotBilgi = null;
    let aktif = null; // { id, baslik, beklenen, geojson, ozet }

    // Senaryo seçilince haritayı yumuşak bir uçuşla bölgeye götür
    // (hareket azaltma tercihinde doğrudan atla)
    function bolgeyeGit(sinir) {
      const secenek = { padding: [30, 30], maxZoom: 14 };
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) map.fitBounds(sinir, secenek);
      else map.flyToBounds(sinir, { ...secenek, duration: 1.4 });
    }

    async function listeGetir() {
      if (!liste) liste = await Api.senaryolar();
      return liste;
    }

    async function pilotGetir() {
      if (!pilotBilgi) {
        try { pilotBilgi = await Api.pilot(); } catch { pilotBilgi = null; }
      }
      return pilotBilgi;
    }

    function yanginCiz(p, latlng) {
      const ikon = L.divIcon({
        className: "",
        iconSize: [30, 30],
        iconAnchor: [15, 15],
        html: '<div class="senaryo-yangin" aria-hidden="true"><span>🔥</span></div>'
      });
      L.marker(latlng, { icon: ikon, zIndexOffset: 1000, keyboard: false })
        .bindTooltip(`
          <strong>${htmlKacis(p.ad || "Yangın")}</strong><br>
          Risk %${Math.round((p.risk ?? 0) * 100)} · eğim ${p.egim_derece ?? "—"}°<br>
          Rüzgar ${p.ruzgar_hizi ?? "—"} km/s, ${p.ruzgar_yonu ?? "—"}°'den<br>
          Baş yönü ${p.bas_yonu ?? "—"}° · ${p.yayilma_m_sa_bas ? Math.round(p.yayilma_m_sa_bas) + " m/sa" : "—"}`,
          { direction: "top", className: "senaryo-tooltip", offset: [0, -12] })
        .addTo(katmanlar.yayilim);

      // Baş (en hızlı) yayılma yönü: 1 saatte gidilecek mesafe kadar bir çizgi
      if (p.bas_yonu != null && p.yayilma_m_sa_bas) {
        const hedef = noktaKaydir(latlng, p.bas_yonu, p.yayilma_m_sa_bas);
        L.polyline([latlng, hedef], { color: "#fb923c", weight: 1.2, opacity: 0.8, dashArray: "3 4", interactive: false })
          .addTo(katmanlar.yayilim);
        L.marker(hedef, {
          interactive: false, keyboard: false,
          icon: L.divIcon({
            className: "", iconSize: [16, 16], iconAnchor: [8, 8],
            html: `<div class="senaryo-bas-oku" style="transform: rotate(${p.bas_yonu}deg)">▲</div>`
          })
        }).addTo(katmanlar.yayilim);
      }
    }

    // Bir noktadan pusula açısıyla (0 = kuzey) metre cinsinden kaydır
    function noktaKaydir(latlng, aciDerece, metre) {
      const aci = aciDerece * Math.PI / 180;
      const dLat = (metre * Math.cos(aci)) / 111320;
      const dLon = (metre * Math.sin(aci)) / (111320 * Math.cos(latlng.lat * Math.PI / 180));
      return L.latLng(latlng.lat + dLat, latlng.lng + dLon);
    }

    function kritikPopup(p) {
      const d = DURUM[p.durum] || DURUM.IZLE;
      return `
        <div class="senaryo-popup">
          <div class="senaryo-popup-ust">
            <span class="durum-rozet" style="background:${d.renk}">${d.etiket.toUpperCase()}</span>
            <span class="senaryo-popup-sira">#${p.sira ?? "—"}</span>
          </div>
          <strong>${htmlKacis(alanAdi(p))}</strong>
          <span class="senaryo-popup-tip">${htmlKacis(TIP_ADI[p.tip] || p.tip || "")}</span>
          <dl>
            <dt>Öncelik (${htmlKacis(TIP_ADI[p.tip] || p.tip || "alan")})</dt><dd>%${Math.round((p.oncelik ?? 0) * 100)}</dd>
            <dt>Yangın tehdidi</dt><dd>%${Math.round((p.tehdit ?? 0) * 100)}</dd>
            <dt>Yangının varışı</dt><dd>~${dk(p.yangin_varis_dk)}</dd>
            <dt>Hazırlık + tahliye</dt><dd>${dk(p.hazirlik_dk)} + ${dk(p.tahliye_dk)}</dd>
            <dt>Güvenlik payı</dt><dd class="${(p.guvenlik_payi_dk ?? 0) < 0 ? "negatif" : ""}">${dk(p.guvenlik_payi_dk)}</dd>
            <dt>Kötü durumda</dt><dd class="${(p.guvenlik_payi_kotu_dk ?? 0) < 0 ? "negatif" : ""}">${dk(p.guvenlik_payi_kotu_dk)}</dd>
            <dt>Tahliye skoru</dt><dd>%${Math.round((p.tahliye_skoru ?? 0) * 100)}</dd>
            ${p.rota_uzunluk_km != null ? `<dt>Toplanma alanına</dt><dd>${p.rota_uzunluk_km} km</dd>` : ""}
          </dl>
          ${p.aciklama ? `<p>${htmlKacis(p.aciklama)}</p>` : ""}
          <button type="button" class="rota-buraya" data-lat="${p.lat}" data-lon="${p.lon}" data-ad="${htmlKacis(alanAdi(p))}">Buraya rota çiz</button>
        </div>`;
    }

    function katmanlariTemizle() {
      Object.entries(katmanlar).forEach(([ad, k]) => ad === "tehdit" ? k.setLatLngs([]) : k.clearLayers());
    }

    // Tehdit ızgarası: senaryo kimliği (dinamikte "önce" aşaması temel senaryo) ya da canlı mod
    async function tehditCiz() {
      katmanlar.tehdit.setLatLngs([]);
      if (!aktif) return;
      const id = aktif.id;
      let kaynak = id === CANLI_ID ? undefined : id;
      if (DINAMIK_TEMEL[id]) {
        if (aktif.asama !== "once") return; // backend dinamik senaryonun "sonra" ızgarasını sunmuyor
        kaynak = DINAMIK_TEMEL[id];
      }
      try {
        const iz = aktif.tehditOnbellek?.[kaynak ?? CANLI_ID] || await Api.tehditIzgarasi(kaynak);
        if (aktifDegistiMi(id)) return;
        aktif.tehditOnbellek = { ...(aktif.tehditOnbellek || {}), [kaynak ?? CANLI_ID]: iz };
        katmanlar.tehdit.setLatLngs((iz.noktalar || []).filter(n => n[2] > 0.03));
      } catch {
        // tehdit ızgarası alınamazsa diğer katmanlar yine çalışır
      }
    }

    function aktifDegistiMi(id) {
      return !aktif || aktif.id !== id;
    }

    function ciz(geojson) {
      katmanlariTemizle();
      kritikMarkerlari.clear();
      tahliyeRotalari.length = 0;

      // Önce alanlar (altta), sonra rotalar, en üstte noktalar
      const sirali = [...geojson.features].sort((a, b) => {
        const sira = { tahmini_cevre: 0, tahmini_cevre_kotu: 1, rota_tahliye: 2, rota_en_kisa_reddedilen: 3, rota_mudahale: 4, kritik_alan: 5, yangin: 6 };
        return (sira[a.properties.katman] ?? 9) - (sira[b.properties.katman] ?? 9);
      });

      sirali.forEach(f => {
        const p = f.properties;
        const tek = { type: "Feature", geometry: f.geometry, properties: p };
        switch (p.katman) {
          case "tahmini_cevre": {
            const ilk = p.saat === 1;
            L.geoJSON(tek, {
              style: { color: "#f97316", weight: ilk ? 0.9 : 0.7, opacity: ilk ? 0.7 : 0.5, fillColor: "#f97316", fillOpacity: ilk ? 0.12 : 0.05, dashArray: ilk ? null : "3 4", className: "senaryo-cevre" },
              interactive: false
            }).addTo(katmanlar.yayilim);
            break;
          }
          case "tahmini_cevre_kotu":
            L.geoJSON(tek, {
              style: { color: "#ef4444", weight: 0.7, opacity: 0.45, fill: false, dashArray: "1 4", className: "senaryo-cevre" },
              interactive: false
            }).addTo(katmanlar.yayilim);
            break;
          case "yangin":
            yanginCiz(p, L.latLng(f.geometry.coordinates[1], f.geometry.coordinates[0]));
            break;
          case "kritik_alan": {
            const d = DURUM[p.durum] || DURUM.IZLE;
            const m = L.circleMarker([f.geometry.coordinates[1], f.geometry.coordinates[0]], {
              radius: d.yaricap, color: "#111", weight: 1, fillColor: d.renk, fillOpacity: 0.95
            }).bindPopup(kritikPopup(p), { className: "senaryo-popup-kap", maxWidth: 260 });
            if (gorunenDurumlar.has(p.durum)) m.addTo(katmanlar.kritik);
            if (p.sira != null) kritikMarkerlari.set(p.sira, { marker: m, durum: p.durum });
            m.on("popupopen", () => tahliyeRotasiniVurgula(m.getLatLng(), true));
            m.on("popupclose", () => tahliyeRotasiniVurgula(m.getLatLng(), false));
            break;
          }
          case "rota_mudahale":
          case "rota_en_kisa_reddedilen":
          case "rota_tahliye": {
            const s = ROTA_STILI[p.katman];
            const ipucu = p.katman === "rota_mudahale"
              ? `Müdahale: ${htmlKacis(p.istasyon || "itfaiye")} · ${km(p.uzunluk_m)}, ${dk(p.sure_dk)}`
              : p.katman === "rota_tahliye"
                ? `Tahliye: ${htmlKacis(p.alan || "")} · ${km(p.uzunluk_m)}, ${dk(p.sure_dk)}`
                : `Reddedilen en kısa rota · ${km(p.uzunluk_m)}, ${dk(p.sure_dk)}`;
            L.geoJSON(tek, { style: { color: "#0b1220", weight: s.kalinlik + 1.5, opacity: 0.45 }, interactive: false })
              .addTo(katmanlar.rotalar);
            const cizgi = L.geoJSON(tek, {
              style: {
                color: s.renk, weight: s.kalinlik, opacity: 0.95, dashArray: s.kesikli || null,
                className: p.katman === "rota_mudahale" ? "rota-akis-cizgisi" : ""
              }
            }).bindTooltip(ipucu, { sticky: true, className: "senaryo-tooltip" })
              .addTo(katmanlar.rotalar);
            if (p.katman === "rota_tahliye") {
              const ilk = f.geometry.coordinates[0];
              tahliyeRotalari.push({ katman: cizgi, bas: L.latLng(ilk[1], ilk[0]) });
            }
            break;
          }
        }
      });

      // İtfaiye istasyonları (/pilot)
      (pilotBilgi?.itfaiyeler || []).forEach(i => {
        L.marker([i.lat, i.lon], {
          keyboard: false,
          icon: L.divIcon({ className: "", iconSize: [22, 22], iconAnchor: [11, 11], html: '<div class="senaryo-itfaiye" aria-hidden="true">🚒</div>' })
        }).bindTooltip(htmlKacis(i.isim), { direction: "top", className: "senaryo-tooltip", offset: [0, -8] })
          .addTo(katmanlar.yayilim);
      });
    }

    // Tahliye rotası kritik alandan başlar; popup'ı açılan alana en yakın başlangıçlı rota vurgulanır
    function tahliyeRotasiniVurgula(latlng, vurgula) {
      let en = null, enMesafe = 800; // m
      tahliyeRotalari.forEach(r => {
        const d = map.distance(latlng, r.bas);
        if (d < enMesafe) { en = r; enMesafe = d; }
      });
      if (!en) return;
      en.katman.setStyle(vurgula
        ? { weight: 3, opacity: 1, dashArray: null }
        : { weight: ROTA_STILI.rota_tahliye.kalinlik, opacity: 0.95, dashArray: ROTA_STILI.rota_tahliye.kesikli });
      if (vurgula) en.katman.bringToFront();
    }

    function durumlariGoster(durumlar) {
      gorunenDurumlar = new Set(durumlar);
      kritikMarkerlari.forEach(({ marker, durum }) => {
        if (gorunenDurumlar.has(durum)) katmanlar.kritik.addLayer(marker);
        else katmanlar.kritik.removeLayer(marker);
      });
    }

    async function sec(id) {
      const temelId = DINAMIK_TEMEL[id];
      const [senaryolar, geojson, , temelGeojson] = await Promise.all([
        listeGetir(), Api.senaryo(id), pilotGetir(), temelId ? Api.senaryo(temelId) : null
      ]);
      const bilgi = senaryolar.find(s => s.id === id) || { id, baslik: id, beklenen: "" };
      aktif = { ...bilgi, geojson, ozet: ozetCikar(geojson), asama: null, asamalar: null, degisim: null };
      if (temelGeojson) {
        const once = { geojson: temelGeojson, ozet: ozetCikar(temelGeojson) };
        const sonra = { geojson, ozet: aktif.ozet };
        aktif.asamalar = { once, sonra };
        aktif.asama = "sonra";
        aktif.degisim = degisimHesapla(once.ozet, sonra.ozet);
      }
      ciz(geojson);
      degisenleriIsaretle();
      tehditCiz();
      const sinir = L.geoJSON(geojson).getBounds();
      if (sinir.isValid()) bolgeyeGit(sinir);
      if (degisince) degisince(aktif);
      return aktif;
    }

    // Dinamik senaryoda durumu değişen alanların etrafına halka
    function degisenleriIsaretle() {
      if (!aktif?.degisim || aktif.asama !== "sonra") return;
      aktif.degisim.alanlar.forEach(k => {
        L.circleMarker([k.lat, k.lon], {
          radius: 12, color: "#fff", weight: 1.5, dashArray: "3 3", fill: false, interactive: false,
          className: "degisen-alan-halka"
        }).addTo(katmanlar.kritik);
      });
    }

    // Dinamik senaryoda "önce" / "sonra" aşaması arasında geç
    function asamaSec(asama) {
      if (!aktif?.asamalar || !aktif.asamalar[asama]) return;
      aktif.asama = asama;
      aktif.geojson = aktif.asamalar[asama].geojson;
      aktif.ozet = aktif.asamalar[asama].ozet;
      ciz(aktif.geojson);
      degisenleriIsaretle();
      tehditCiz();
      if (degisince) degisince(aktif);
    }

    // Canlı mod: senaryo yerine veritabanındaki gerçek (FIRMS) yangınlar.
    // /tahliye + /mudahale + /tehdit-izgarasi yanıtları senaryo GeoJSON'uyla aynı
    // "katman" yapısına çevrilir; böylece çizim, liste ve rota kodu aynen çalışır.
    async function canliSec() {
      await pilotGetir();
      const [tahliye, mudahale, izgara] = await Promise.all([
        Api.tahliye(undefined, 500), Api.mudahale(undefined), Api.tehditIzgarasi(undefined)
      ]);
      const ozellikler = [
        ...cevreOzellikleri(izgara.tahmini_cevre_1sa, 1),
        ...cevreOzellikleri(izgara.tahmini_cevre_3sa, 3),
        ...(tahliye.veri || []).map(k => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: [k.lon, k.lat] },
          properties: { ...k, katman: "kritik_alan" }
        }))
      ];
      if (mudahale.bulundu && mudahale.rota) {
        ozellikler.push({
          ...mudahale.rota,
          properties: { ...mudahale.rota.properties, katman: "rota_mudahale", istasyon: mudahale.istasyon, aciklama_metni: mudahale.aciklama }
        });
      }
      const geojson = { type: "FeatureCollection", features: ozellikler };
      aktif = {
        id: CANLI_ID,
        baslik: "Canlı — gerçek yangınlar (FIRMS)",
        beklenen: "Veritabanındaki gerçek yangın noktalarından (pilot bölgedekiler) hesaplanan tahliye önceliği, müdahale rotası ve yayılım tehdidi.",
        geojson, ozet: ozetCikar(geojson), asama: null, asamalar: null, degisim: null,
        tehditOnbellek: { [CANLI_ID]: izgara }
      };
      ciz(geojson);
      tehditCiz();
      const sinir = L.geoJSON(geojson).getBounds();
      if (sinir.isValid()) bolgeyeGit(sinir);
      if (degisince) degisince(aktif);
      return aktif;
    }

    function kapat() {
      aktif = null;
      katmanlariTemizle();
      kritikMarkerlari.clear();
      if (degisince) degisince(null);
    }

    function kritikAlanaGit(sira) {
      const kayit = kritikMarkerlari.get(sira);
      if (!kayit) return;
      const m = kayit.marker;
      if (!katmanlar.kritik.hasLayer(m)) katmanlar.kritik.addLayer(m); // filtreyle gizlenmişse göster
      if (!map.hasLayer(katmanlar.kritik)) map.addLayer(katmanlar.kritik);
      map.setView(m.getLatLng(), Math.max(map.getZoom(), 14));
      m.openPopup();
    }

    return {
      katmanlar,
      listeGetir,
      pilotGetir,
      sec,
      kapat,
      kritikAlanaGit,
      durumlariGoster,
      asamaSec,
      canliSec,
      CANLI_ID,
      gorunenDurumlar: () => new Set(gorunenDurumlar),
      aktif: () => aktif,
      lejantHtml() {
        return `
          <strong>Pilot Senaryo</strong>
          ${map.hasLayer(katmanlar.tehdit) ? `<div class="lejant-gradyan" style="background: linear-gradient(90deg, #fde68a, #fb923c, #ef4444, #7f1d1d)"></div>
          <div class="lejant-gradyan-etiket"><span>Yayılım tehdidi düşük</span><span>yüksek</span></div>` : ""}
          <div class="lejant-satir"><span class="lejant-kare" style="background:rgba(249,115,22,.45); border:1px solid #f97316"></span>Tahmini yayılım (1 sa)</div>
          <div class="lejant-satir"><span class="lejant-kare" style="background:rgba(249,115,22,.15); border:1px dashed #f97316"></span>Tahmini yayılım (3 sa)</div>
          <div class="lejant-satir"><span class="lejant-kare" style="border:1px dotted #ef4444"></span>Kötü durum (%35 hızlı)</div>
          ${Object.values(ROTA_STILI).map(s => `<div class="lejant-satir"><span class="yol-cizgi" style="background:${s.kesikli ? "none" : s.renk}; height:${s.kesikli ? 0 : 3}px; border-top:${s.kesikli ? `2.5px dashed ${s.renk}` : "none"}"></span>${s.etiket}</div>`).join("")}
          ${Object.values(DURUM).map(d => `<div class="lejant-satir"><span class="lejant-renk" style="background:${d.renk}"></span>Kritik alan: ${d.etiket}</div>`).join("")}`;
      }
    };
  }

  return { DURUM, TIP_ADI, CANLI_ID_SABIT: CANLI_ID, olustur, alanAdi, dk, km };
})();
