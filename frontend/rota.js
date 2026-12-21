// AteşKes — Rota açıklaması ve rota planlama (Sultan'ın rota motoru, /rota)
//
// 1) Seçili senaryonun müdahale rotası için "neden bu rota?" açıklaması:
//    /mudahale → istasyon + hedef, /rota → rota motorunun kendi gerekçeleri
//    (en kısa rotayla karşılaştırma). Karşılaştırma tablosu senaryo GeoJSON'undaki
//    rota_mudahale / rota_en_kisa_reddedilen özelliklerinden gelir.
// 2) Kullanıcının haritadan başlangıç (A) ve hedef (B) seçip, seçili senaryonun
//    yangın koşullarında rota hesaplatması (itfaiye aracı veya binek tahliye).

const RotaPlanlama = (() => {
  // Karşılaştırma tablosu satırları: [etiket, özellik → metin, düşük olan iyi mi]
  const SATIRLAR = [
    ["Uzunluk", p => `${(p.uzunluk_m / 1000).toFixed(1)} km`, p => p.uzunluk_m],
    ["Süre", p => `${p.sure_dk.toFixed(1)} dk`, p => p.sure_dk],
    ["En dik yokuş", p => `%${Math.round(p.maks_egim_yuzde)}`, p => p.maks_egim_yuzde],
    ["%15'ten dik yol", p => `${Math.round(p.dik_yol_m)} m`, p => p.dik_yol_m],
    ["En yüksek yangın tehdidi", p => `%${Math.round(p.maks_tehdit * 100)}`, p => p.maks_tehdit],
    ["Orman yolu", p => `${((p.yol_tipi_m?.orman_yolu || 0) / 1000).toFixed(1)} km`, p => p.yol_tipi_m?.orman_yolu || 0]
  ];

  function karsilastirmaTablosu(onerilen, enKisa, { enKisaEtiket = "En kısa" } = {}) {
    if (!onerilen) return "";
    const ayni = enKisa && Math.abs(enKisa.uzunluk_m - onerilen.uzunluk_m) < 1 && Math.abs(enKisa.sure_dk - onerilen.sure_dk) < 0.01;
    const satirlar = SATIRLAR.map(([etiket, metin, deger]) => {
      let o = "", k = "";
      if (enKisa && !ayni) {
        const a = deger(onerilen), b = deger(enKisa);
        if (a < b) o = "iyi"; else if (b < a) k = "iyi";
      }
      return `<tr><th scope="row">${etiket}</th><td class="${o}">${metin(onerilen)}</td>${enKisa && !ayni ? `<td class="${k}">${metin(enKisa)}</td>` : ""}</tr>`;
    }).join("");
    return `
      <table class="rota-tablo">
        <thead><tr><th></th><th scope="col"><span class="rota-renk onerilen"></span>Önerilen</th>${enKisa && !ayni ? `<th scope="col"><span class="rota-renk en-kisa"></span>${enKisaEtiket}</th>` : ""}</tr></thead>
        <tbody>${satirlar}</tbody>
      </table>`;
  }

  function nedenListesi(aciklama) {
    if (!aciklama || !aciklama.length) return "";
    return `<ul class="rota-nedenler">${aciklama.map(a => `<li>${htmlKacis(a)}</li>`).join("")}</ul>`;
  }

  // Canlı modda /rota ve /mudahale'ye senaryo gönderilmez (backend gerçek yangınları kullanır)
  function senaryoParametresi(aktif) {
    return aktif && aktif.id !== Senaryo.CANLI_ID_SABIT ? aktif.id : undefined;
  }

  function mesafe(a, b) {
    const r = Math.PI / 180;
    const x = (b[1] - a[1]) * r * Math.cos((a[0] + b[0]) / 2 * r);
    const y = (b[0] - a[0]) * r;
    return Math.hypot(x, y) * 6371000;
  }

  function olustur(map, senaryo) {
    const katman = L.layerGroup();
    const durum = { bas: null, hedef: null, basAd: null, hedefAd: null, secim: null };
    let isaretler = { bas: null, hedef: null };

    const el = id => document.getElementById(id);

    function noktaIsareti(tur, latlng) {
      if (isaretler[tur]) katman.removeLayer(isaretler[tur]);
      isaretler[tur] = L.marker(latlng, {
        keyboard: false,
        zIndexOffset: 1200,
        icon: L.divIcon({
          className: "", iconSize: [24, 24], iconAnchor: [12, 12],
          html: `<div class="rota-nokta-isaret ${tur}">${tur === "bas" ? "A" : "B"}</div>`
        })
      }).addTo(katman);
    }

    function arayuzGuncelle() {
      const aktif = senaryo.aktif();
      const bolum = el("rota-planla");
      bolum.hidden = !aktif;
      if (!aktif) return;
      const dinamik = aktif.id === "dinamik_ruzgar_donusu";
      el("rota-dinamik-not").hidden = !dinamik;
      el("rota-kontroller").hidden = dinamik;

      const yaz = (tur, metinId, varsayilan) => {
        const b = el(`rota-${tur}-sec`);
        b.classList.toggle("seciliyor", durum.secim === tur);
        b.setAttribute("aria-pressed", String(durum.secim === tur));
        el(metinId).textContent = durum.secim === tur
          ? "Haritada bir noktaya tıklayın…"
          : durum[tur] ? (durum[`${tur}Ad`] || `${durum[tur][0].toFixed(4)}, ${durum[tur][1].toFixed(4)}`) : varsayilan;
      };
      yaz("bas", "rota-bas-metin", "Başlangıç seç");
      yaz("hedef", "rota-hedef-metin", "Hedef seç");
      el("rota-hesapla").disabled = !(durum.bas && durum.hedef);
      map.getContainer().classList.toggle("nokta-seciliyor", !!durum.secim);
    }

    async function bboxIcindeMi(latlng) {
      const p = await senaryo.pilotGetir();
      if (!p?.bbox) return true;
      const [minLat, minLon, maxLat, maxLon] = p.bbox;
      return latlng.lat >= minLat && latlng.lat <= maxLat && latlng.lng >= minLon && latlng.lng <= maxLon;
    }

    function noktaAyarla(tur, latlng, ad = null) {
      durum[tur] = [latlng.lat, latlng.lng];
      durum[`${tur}Ad`] = ad;
      noktaIsareti(tur, latlng);
      arayuzGuncelle();
    }

    // Haritaya tıklama — yalnızca nokta seçim modundayken
    map.on("click", async (e) => {
      if (!durum.secim) return;
      const tur = durum.secim;
      durum.secim = null;
      if (!(await bboxIcindeMi(e.latlng))) {
        Durum.hata("rota", "Rota yalnızca Marmaris pilot bölgesi içinde hesaplanabiliyor. Bölge içinde bir nokta seçin.");
        arayuzGuncelle();
        return;
      }
      Durum.kapat("rota");
      noktaAyarla(tur, e.latlng);
    });

    async function hesapla() {
      const aktif = senaryo.aktif();
      if (!aktif || !durum.bas || !durum.hedef) return;
      const profil = document.querySelector('input[name="rota-profil"]:checked').value;
      const sonuc = el("rota-sonuc");
      sonuc.innerHTML = '<p class="rota-bilgi">Rota hesaplanıyor…</p>';
      Durum.kapat("rota");
      try {
        const r = await Api.rota(durum.bas, durum.hedef, { profil, senaryo: senaryoParametresi(aktif) });
        cizgileriTemizle();
        if (!r.bulundu) {
          sonuc.innerHTML = `<p class="rota-bilgi uyari">Rota bulunamadı. ${htmlKacis(r.aciklama?.join?.(" ") || r.aciklama || "")}</p>`;
          return;
        }
        if (r.en_kisa) {
          L.geoJSON(r.en_kisa, { style: { color: "#f87171", weight: 1.3, dashArray: "4 5", opacity: 0.85 } })
            .bindTooltip("En kısa rota (karşılaştırma)", { sticky: true, className: "senaryo-tooltip" }).addTo(katman);
        }
        L.geoJSON(r.onerilen, { style: { color: "#0b1220", weight: 4, opacity: 0.5 }, interactive: false }).addTo(katman);
        L.geoJSON(r.onerilen, { style: { color: "#c084fc", weight: 2.4, opacity: 0.95, className: "rota-akis-cizgisi" } })
          .bindTooltip("Planlanan rota (önerilen)", { sticky: true, className: "senaryo-tooltip" }).addTo(katman);

        sonuc.innerHTML = `
          ${nedenListesi(r.aciklama)}
          ${karsilastirmaTablosu(r.onerilen.properties, r.en_kisa?.properties)}
          <p class="rota-bilgi">Profil: ${profil === "itfaiye" ? "itfaiye aracı (en fazla %25 yokuş)" : "binek araçla tahliye (en fazla %30 yokuş)"}</p>`;
        lejantGuncelle();
        const sinir = L.geoJSON(r.onerilen).getBounds();
        if (sinir.isValid()) map.fitBounds(sinir.pad(0.2), { maxZoom: 15 });
      } catch (err) {
        sonuc.innerHTML = "";
        Durum.hata("rota", `Rota hesaplanamadı: ${err.message}`, hesapla);
      }
    }

    function cizgileriTemizle() {
      katman.eachLayer(l => { if (l !== isaretler.bas && l !== isaretler.hedef) katman.removeLayer(l); });
    }

    function temizle() {
      katman.clearLayers();
      isaretler = { bas: null, hedef: null };
      Object.assign(durum, { bas: null, hedef: null, basAd: null, hedefAd: null, secim: null });
      const sonuc = el("rota-sonuc");
      if (sonuc) sonuc.innerHTML = "";
      arayuzGuncelle();
      if (typeof lejantGuncelle === "function") lejantGuncelle();
    }

    // Kritik alan popup'ındaki "Buraya rota" — başlangıç seçilmediyse en yakın itfaiye
    async function hedefAyarla(lat, lon, ad) {
      noktaAyarla("hedef", L.latLng(lat, lon), ad);
      if (!durum.bas) {
        const p = await senaryo.pilotGetir();
        const itfaiyeler = p?.itfaiyeler || [];
        if (itfaiyeler.length) {
          const enYakin = itfaiyeler.reduce((a, b) => mesafe([lat, lon], [a.lat, a.lon]) <= mesafe([lat, lon], [b.lat, b.lon]) ? a : b);
          noktaAyarla("bas", L.latLng(enYakin.lat, enYakin.lon), enYakin.isim);
        }
      }
      if (durum.bas) hesapla();
    }

    // Senaryonun müdahale rotası için gerekçe + karşılaştırma tablosu
    async function mudahaleNedeniniGoster(aktif) {
      const kutu = el("senaryo-rota-neden");
      if (!kutu || !aktif) return;
      const tablo = karsilastirmaTablosu(aktif.ozet.mudahale, aktif.ozet.reddedilen, { enKisaEtiket: "En kısa (reddedildi)" });
      kutu.innerHTML = tablo;
      if (aktif.id === "dinamik_ruzgar_donusu") return; // /mudahale dinamik senaryoyu desteklemiyor
      try {
        const [m, p] = await Promise.all([Api.mudahale(senaryoParametresi(aktif)), senaryo.pilotGetir()]);
        const ist = (p?.itfaiyeler || []).find(i => i.isim === m.istasyon);
        if (!m.bulundu || !ist || senaryo.aktif()?.id !== aktif.id) return;
        const r = await Api.rota([ist.lat, ist.lon], m.hedef, { profil: "itfaiye", senaryo: senaryoParametresi(aktif) });
        if (senaryo.aktif()?.id !== aktif.id) return; // bu arada senaryo değiştiyse
        kutu.innerHTML = `<p class="rota-neden-baslik">Neden bu rota?</p>${nedenListesi(r.aciklama)}${tablo}`;
      } catch {
        // gerekçe alınamazsa tablo yine de gösterilir
      }
    }

    // Panel kontrolleri
    ["bas", "hedef"].forEach(tur => {
      el(`rota-${tur}-sec`).addEventListener("click", () => {
        durum.secim = durum.secim === tur ? null : tur;
        arayuzGuncelle();
      });
    });
    el("rota-hesapla").addEventListener("click", hesapla);
    el("rota-temizle").addEventListener("click", temizle);
    document.querySelectorAll('input[name="rota-profil"]').forEach(r =>
      r.addEventListener("change", () => { if (durum.bas && durum.hedef) hesapla(); }));

    return {
      katman,
      arayuzGuncelle,
      temizle,
      hedefAyarla,
      mudahaleNedeniniGoster,
      hesapla,
      seciliyorMu: () => !!durum.secim
    };
  }

  return { olustur, karsilastirmaTablosu, nedenListesi };
})();
