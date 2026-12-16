// AteşKes — Risk modeli görselleştirmesi (Sultan'ın risk_model_v1'i)
//
// /risk-haritasi: Muğla'da 0.1° (~10 km) hücrelerde, bugün veya yarın yeni
// bir yangın başlama olasılığı. Mutlak olasılıklar çok küçük olduğu için
// kullanıcıya "göreli risk" (ortalama güne göre kaç kat) ve 5 seviye gösterilir.
// Seviyeler risk_modeli.seviye() ile aynı: <0.75 çok düşük, 0.75-2 düşük,
// 2-4 orta, 4-8 yüksek, ≥8 çok yüksek.
//
// Model Mayıs-Ekim için eğitildi; mevsim dışında backend değerleri yine
// döndürür ama kapsam_disi_mevsim=true ile işaretler — bunu kullanıcıya söylüyoruz.

const ModelRiski = (() => {
  const SEVIYELER = [
    { ad: "çok yüksek", renk: "#dc2626", alfa: 0.55, aralik: "≥ 8×" },
    { ad: "yüksek", renk: "#f97316", alfa: 0.45, aralik: "4–8×" },
    { ad: "orta", renk: "#facc15", alfa: 0.33, aralik: "2–4×" },
    { ad: "düşük", renk: "#a3e635", alfa: 0.16, aralik: "0.75–2×" },
    { ad: "çok düşük", renk: "#64748b", alfa: 0.06, aralik: "< 0.75×" }
  ];
  const ORTA_VE_USTU = new Set(["orta", "yüksek", "çok yüksek"]);
  const YARIM_HUCRE = 0.05; // hücre boyutu 0.1°, lat/lon hücre merkezi

  const FWI_SINIFI = {
    cok_dusuk: "çok düşük", dusuk: "düşük", orta: "orta",
    yuksek: "yüksek", cok_yuksek: "çok yüksek", asiri: "aşırı"
  };

  function seviyeBilgisi(ad) {
    return SEVIYELER.find(s => s.ad === ad) || SEVIYELER[SEVIYELER.length - 1];
  }

  function gunMetni(gun) {
    return gun === 1 ? "yarın" : "bugün";
  }

  function olustur(map, { degisince } = {}) {
    const katman = L.layerGroup();
    const veriler = {}; // gun -> { hucreler, alinma }
    let gun = 0;
    let sadeceOrtaUstu = false;
    let yukleniyor = null;

    function hucreIpucu(h) {
      const s = seviyeBilgisi(h.seviye);
      return `
        <div class="model-ipucu">
          <strong style="color:${s.renk}">${h.seviye.toUpperCase()}</strong> · ortalama günün ${h.goreli_risk}× katı<br>
          Yangın başlama olasılığı: %${(h.olasilik * 100).toFixed(2)}<br>
          FWI: ${h.fwi}
          ${h.kapsam_disi_mevsim ? '<br><em>Mevsim dışı — yalnızca bilgi amaçlı</em>' : ""}
        </div>`;
    }

    function ciz() {
      katman.clearLayers();
      const veri = veriler[gun];
      if (!veri) return;
      veri.hucreler
        .filter(h => !sadeceOrtaUstu || ORTA_VE_USTU.has(h.seviye))
        .forEach(h => {
          const s = seviyeBilgisi(h.seviye);
          L.rectangle(
            [[h.lat - YARIM_HUCRE, h.lon - YARIM_HUCRE], [h.lat + YARIM_HUCRE, h.lon + YARIM_HUCRE]],
            {
              // "çok düşük" hücrelerde kenarlık yok — haritada ızgara kalabalığı olmasın
              stroke: s.alfa > 0.1, color: s.renk, weight: 0.6, opacity: Math.min(s.alfa + 0.2, 0.8),
              fillColor: s.renk, fillOpacity: s.alfa
            }
          ).bindTooltip(hucreIpucu(h), { sticky: true, className: "model-tooltip", direction: "top" })
            .addTo(katman);
        });
    }

    async function yukle(hedefGun) {
      if (veriler[hedefGun]) return veriler[hedefGun];
      if (yukleniyor && yukleniyor.gun === hedefGun) return yukleniyor.soz;
      const soz = (async () => {
        Durum.kapat("model");
        Durum.yuklemeBasla("model", `Model risk haritası (${gunMetni(hedefGun)}) yükleniyor…`);
        try {
          const yanit = await Api.riskHaritasi(hedefGun);
          veriler[hedefGun] = { hucreler: yanit.hucreler || [], alinma: new Date() };
          if (veriler[hedefGun].hucreler.some(h => h.kapsam_disi_mevsim)) {
            Durum.bilgi("model", "Risk modeli Mayıs–Ekim için eğitildi; şu an mevsim dışı. Hücre değerleri yalnızca bilgi amaçlıdır.");
          }
          return veriler[hedefGun];
        } catch (err) {
          Durum.hata("model", `Model risk haritası alınamadı: ${err.message}`, () => yukle(hedefGun).then(ciz));
          throw err;
        } finally {
          Durum.yuklemeBitti("model");
          yukleniyor = null;
        }
      })();
      yukleniyor = { gun: hedefGun, soz };
      return soz;
    }

    async function guncelle() {
      try {
        await yukle(gun);
      } catch {
        return;
      }
      ciz();
      if (degisince) degisince();
    }

    // Katman haritaya eklendiğinde (Katmanlar panelinden açıldığında) veri çek
    katman.on("add", guncelle);

    return {
      katman,
      gunSec(yeniGun) {
        gun = yeniGun;
        if (map.hasLayer(katman)) guncelle();
      },
      sadeceOrtaUstuAyarla(deger) {
        sadeceOrtaUstu = deger;
        ciz();
      },
      // Periyodik yenileme için: önbelleği boşaltıp açıksa yeniden çek
      yenile() {
        delete veriler[0];
        delete veriler[1];
        if (map.hasLayer(katman)) return guncelle();
      },
      ozet() {
        const veri = veriler[gun];
        if (!veri) return null;
        const sayim = Object.fromEntries(SEVIYELER.map(s => [s.ad, 0]));
        veri.hucreler.forEach(h => { if (h.seviye in sayim) sayim[h.seviye]++; });
        return {
          gun,
          alinma: veri.alinma,
          hucreSayisi: veri.hucreler.length,
          sayim,
          kapsamDisi: veri.hucreler.some(h => h.kapsam_disi_mevsim)
        };
      },
      lejantHtml() {
        const veri = veriler[gun];
        const saat = veri ? veri.alinma.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }) : "—";
        return `
          <strong>Model Riski (${gunMetni(gun)})</strong>
          ${SEVIYELER.filter(s => !sadeceOrtaUstu || ORTA_VE_USTU.has(s.ad)).map(s =>
            `<div class="lejant-satir"><span class="lejant-kare" style="background:${s.renk}; opacity:${Math.min(s.alfa + 0.35, 1)}"></span>${s.ad} <span class="lejant-soluk">${s.aralik}</span></div>`
          ).join("")}
          <div class="lejant-not">risk_model_v1 · 0.1° hücre · ${saat}</div>`;
      }
    };
  }

  // Popup için: tek noktanın model değerlendirmesi (/risk). Aynı nokta için
  // tekrar istek atmamak adına önbellekli.
  const noktaOnbellek = new Map();
  function noktaDegerlendirmesi(lat, lon) {
    const anahtar = `${(+lat).toFixed(3)},${(+lon).toFixed(3)}`;
    if (!noktaOnbellek.has(anahtar)) {
      const soz = Api.risk(lat, lon);
      soz.catch(() => noktaOnbellek.delete(anahtar));
      noktaOnbellek.set(anahtar, soz);
    }
    return noktaOnbellek.get(anahtar);
  }

  function kacis(metin) {
    return String(metin ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // Dönüş değeri HTML'dir; backend'den gelen metinler kaçırılır.
  function degerlendirmeMetni(r) {
    if (!r || !r.seviye) return { ana: "Değerlendirme yok", alt: r && r.neden ? kacis(r.neden) : "" };
    const yontem = r.yontem === "model_v1" ? "Model v1" : "Kural tabanlı (yedek)";
    const parcalar = [];
    if (r.yontem === "model_v1" && r.goreli_risk != null) parcalar.push(`ortalama günün ${r.goreli_risk}×`);
    if (r.fwi != null) parcalar.push(`FWI ${r.fwi}${r.fwi_sinifi ? ` (${FWI_SINIFI[r.fwi_sinifi] || r.fwi_sinifi})` : ""}`);
    return {
      ana: kacis(`${r.seviye.charAt(0).toUpperCase() + r.seviye.slice(1)} · ${yontem}`),
      alt: [kacis(parcalar.join(" · ")), r.neden ? `Not: ${kacis(r.neden)}` : ""].filter(Boolean).join("<br>")
    };
  }

  return { SEVIYELER, olustur, noktaDegerlendirmesi, degerlendirmeMetni, seviyeBilgisi };
})();
