
const map = L.map('map').setView([37.2153, 28.3636], 10);


// CARTO altlık haritası bu key ile çalışıyor; key'siz istekte her karo
// "API KEY REQUIRED" görseli döner (kaldırmayın).
L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?key=cb1_31bb_1_b53b43996e67049c65f76f0c', {
  attribution: '&copy; OpenStreetMap katkıda bulunanlar &copy; CARTO',
  subdomains: 'abcd',
  maxZoom: 19
}).addTo(map);


// Örnek verinin güncelleme zamanını "şu andan X dk önce" olarak ayarla
function ornekBolgeleriHazirla() {
  const simdi = Date.now();
  return mockBolgeler.map(({ guncelleme_dk_once, ...bolge }) => ({
    ...bolge,
    guncelleme_zamani: new Date(simdi - guncelleme_dk_once * 60000).toISOString()
  }));
}


function riskKategori(risk) {
  if (typeof risk !== "number" || Number.isNaN(risk)) {
    console.warn("risk_skoru eksik/geçersiz geldi, 'veri-yok' olarak işaretlendi:", risk);
    return "veri-yok";
  }
  if (risk < 0.2) return "dusuk";
  if (risk < 0.5) return "orta";
  if (risk < 0.8) return "yuksek";
  return "kritik";
}


function riskBoyutu(kategori) {
  if (kategori === "dusuk") return 14;
  if (kategori === "orta") return 16;
  if (kategori === "yuksek") return 17;
  return 18; // kritik — artık en büyük
}


// Gerçek FIRMS noktalarının adı yok, kimlikleri "nokta_36.85_28.27" gibi.
// Kullanıcıya bunun yerine okunabilir bir etiket göster.
function bolgeAdi(bolge) {
  if (bolge.ad) return bolge.ad;
  const eslesme = /^nokta_(-?[\d.]+)_(-?[\d.]+)$/.exec(bolge.bolge_id || "");
  if (eslesme) {
    return `Yangın noktası (${(+eslesme[1]).toFixed(3)}, ${(+eslesme[2]).toFixed(3)})`;
  }
  return bolge.bolge_id || "İsimsiz bölge";
}

const YON_KISALTMA = ["K", "KD", "D", "GD", "G", "GB", "B", "KB"];

function yonKisaltma(derece) {
  return YON_KISALTMA[Math.round((((derece % 360) + 360) % 360) / 45) % 8];
}

// yangin_yonu_derece meteorolojik kuraldır: rüzgarın GELDİĞİ yön.
// Yangın rüzgarın GİTTİĞİ yöne yayılır (hesaplamalar.ruzgar_egime_uyumlu_mu ile aynı).
function yayilmaYonu(ruzgarGeldigiDerece) {
  return (ruzgarGeldigiDerece + 180) % 360;
}

function ruzgarYonuMetni(derece) {
  return `${yonKisaltma(derece)}'den (${Math.round(derece)}°)`;
}

function yayilmaHiziMetni(hiz) {
  const esleme = {
    yavas: "Yavaş",
    orta: "Orta",
    hizli: "Hızlı"
  };
  return esleme[hiz] ?? "—";
}


const clusterGrup = L.markerClusterGroup({
  iconCreateFunction: function (cluster) {
    const sayi = cluster.getChildCount();
    // Cluster içindeki markerların risk skorlarına bakıp en yüksek olanı bul
    const enYuksekRisk = Math.max(
      ...cluster.getAllChildMarkers().map(m => m.options.riskSkoru)
    );
    const kategori = riskKategori(enYuksekRisk);

    return L.divIcon({
      className: "",
      html: `<div class="cluster-marker ${kategori}"><span>${sayi}</span></div>`,
      iconSize: [40, 40],
      iconAnchor: [20, 20]
    });
  },
  // Hover'da gösterilen kapsama alanının stili — dolgu şeffaf, sadece
  // ince mavi bir kenar çizgisi kalsın.
  polygonOptions: {
    fillColor: "#94a3b8",
    fillOpacity: 0.12,
    color: "#94a3b8",
    weight: 1.5,
    opacity: 0.7
  }
});


const tumMarkerlar = [];

function geojsonDonustur(bolgeler) {
  return {
    type: "FeatureCollection",
    features: bolgeler.map(b => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [b.lon, b.lat] },
      properties: {
        bolge_id: b.bolge_id,
        ad: b.ad,
        lat: b.lat,
        lon: b.lon,
        risk_skoru: b.risk_skoru,
        oncelik_skoru: b.oncelik_skoru,
        tahliye_skoru: b.tahliye_skoru,
        yangin_yonu_derece: b.yangin_yonu_derece,
        yayilma_hizi: b.yayilma_hizi,
        yukseklik_metre: b.yukseklik_metre,
        egim_derece: b.egim_derece,
        guncelleme_zamani: b.guncelleme_zamani
      }
    }))
  };
}


function bolgeleriHaritayaYukle(bolgeler) {
  const geojson = geojsonDonustur(bolgeler);

  // Marker'lar L.geoJSON ile üretilir (pointToLayer), tumMarkerlar'a kaydedilir;
  // haritaya filtreleriUygula() ekler.
  L.geoJSON(geojson, {
    pointToLayer: function (feature, latlng) {
      const props = feature.properties;
      const kategori = riskKategori(props.risk_skoru);
      const boyut = riskBoyutu(kategori);

      const icon = L.divIcon({
        className: "",
        html: `<div class="risk-marker ${kategori}"></div>`,
        iconSize: [boyut, boyut],
        iconAnchor: [boyut / 2, boyut / 2]
      });

      const marker = L.marker(latlng, {
        icon,
        riskSkoru: props.risk_skoru
      });


      marker.bindPopup(() => popupIcerigi(props, kategori), {
        className: `popup-${kategori}`,
        maxWidth: 360,
        // Üstteki durum şeridinin altında kalmasın
        autoPanPaddingTopLeft: L.point(20, 150)
      });

      tumMarkerlar.push({ marker, kategori, ozellikler: props });
      return marker;
    }
  });

  // Marker'lar doğrudan değil, aktif filtrelerden geçirilerek eklenir —
  // "Tekrar dene" ile veri yenilendiğinde de seçili filtreler korunur.
  filtreleriUygula();

  const heatPuanlari = bolgeler
    .filter(b => typeof b.risk_skoru === "number")
    .map(b => [b.lat, b.lon, b.risk_skoru]);
  heatmapKatmani.setLatLngs(heatPuanlari);

  statSeridiniGuncelle();
  hizliYayilimUyarisiniGuncelle();
  filtreSayilariniGuncelle();

  setTimeout(() => {
    map.invalidateSize();
  }, 100);
}


function filtreSayilariniGuncelle() {
  const sayilar = { yuksek: 0, kritik: 0, orta: 0, dusuk: 0, "veri-yok": 0 };
  const gorunenMarkerlar = tumMarkerlar.filter(({ marker }) => clusterGrup.hasLayer(marker));
  gorunenMarkerlar.forEach(({ kategori }) => sayilar[kategori]++);

  document.getElementById("sayi-yuksek").textContent = sayilar.yuksek;
  document.getElementById("sayi-kritik").textContent = sayilar.kritik;
  document.getElementById("sayi-orta").textContent = sayilar.orta;
  document.getElementById("sayi-dusuk").textContent = sayilar.dusuk;
}


function statSeridiniGuncelle() {
  const toplam = tumMarkerlar.length;
  const kritikSayisi = tumMarkerlar.filter(({ kategori }) => kategori === "kritik").length;

  document.getElementById("stat-toplam").textContent = toplam;
  document.getElementById("stat-kritik").textContent = kritikSayisi;
}


// "canli" | "ornek" — örnek veri gösterilirken header'daki rozet açılır,
// istatistik paneli de bu bilgiye göre etiketlenir.
let veriKaynagi = null;

function veriKaynaginiAyarla(kaynak) {
  veriKaynagi = kaynak;
  document.getElementById("veri-rozeti").hidden = kaynak !== "ornek";
}

// Tekrar dene / yeniden yükleme için haritadaki eski bölgeleri temizle
function bolgeleriTemizle() {
  clusterGrup.clearLayers();
  tumMarkerlar.length = 0;
  heatmapKatmani.setLatLngs([]);
}

async function bolgeleriYukle() {
  Durum.kapat("bolgeler");
  Durum.yuklemeBasla("bolgeler", "Yangın noktaları yükleniyor…");
  try {
    const bolgeler = await Api.bolgeler();
    bolgeleriTemizle();
    veriKaynaginiAyarla("canli");
    bolgeleriHaritayaYukle(bolgeler);
    sonGuncellemeyiYaz();
    if (bolgeler.length === 0) {
      Durum.bilgi("bolgeler", "Şu an izlenen bölgede aktif yangın noktası yok.");
    }
  } catch (err) {
    console.warn("Bölge verisine ulaşılamadı, örnek veri kullanılıyor:", err.message);
    bolgeleriTemizle();
    veriKaynaginiAyarla("ornek");
    bolgeleriHaritayaYukle(ornekBolgeleriHazirla());
    Durum.hata("bolgeler", `Canlı veri alınamadı: ${err.message}. Örnek veri gösteriliyor.`, bolgeleriYukle);
  } finally {
    Durum.yuklemeBitti("bolgeler");
  }
}
// --- Isı Haritası (Güncellenmiş renk geçişleri) ---
const heatmapKatmani = L.heatLayer([], {
  radius: 50,
  blur: 50,
  maxZoom: 10,
  minOpacity: 0.35,
  max: 1.0,
  gradient: {
    0.1: "#3b82f6", // Düşük risk: hafif ton
    0.4: "#eab308", // Orta risk: canlı sarı
    0.7: "#f97316", // Yüksek risk: belirgin turuncu
    0.95: "#dc2626" // Kritik risk: derin parlayan kırmızı
  }
});

// --- Yollar (Canvas Görseliyle Tam Uyumlu Mock Veri) ---
// Her yol türü ayrı katman — Katmanlar panelinden ayrı ayrı açılıp kapanır.
const yolKatmanlari = {
  ana: L.layerGroup(),
  tali: L.layerGroup(),
  orman: L.layerGroup()
};

function yolKatmanlariniTemizle() {
  Object.values(yolKatmanlari).forEach(k => k.clearLayers());
}
const mockYollar = [
  // Ana yol: Milas → Muğla merkez → Köyceğiz → Ortaca (D330 hattı, çok noktalı yumuşak güzergah)
  {
    koordinatlar: [
      [37.3164, 27.7847], [37.29, 27.92], [37.26, 28.05], [37.24, 28.18],
      [37.2153, 28.3636], [37.15, 28.42], [37.06, 28.52], [36.98, 28.62],
      [36.9633, 28.6889], [36.92, 28.70], [36.87, 28.71], [36.8394, 28.7594]
    ],
    tip: "ana"
  },
  // Ana yol: Bodrum → Muğla merkez → Fethiye (D400 hattı)
  {
    koordinatlar: [
      [37.0344, 27.4305], [37.08, 27.65], [37.12, 27.85], [37.16, 28.05],
      [37.2153, 28.3636], [37.10, 28.55], [36.95, 28.70], [36.80, 28.85],
      [36.6217, 29.1164]
    ],
    tip: "ana"
  },
  // Orman yolu: Milas → Marmaris iç hat
  {
    koordinatlar: [
      [37.3164, 27.7847], [37.20, 27.95], [37.05, 28.10],
      [36.95, 28.18], [36.8550, 28.2745]
    ],
    tip: "orman"
  },
  // Orman yolu: Köyceğiz → Datça iç hat
  {
    koordinatlar: [
      [36.9633, 28.6889], [36.85, 28.30], [36.78, 27.95], [36.7300, 27.6889]
    ],
    tip: "orman"
  }
];

// Backend (yol_verisi.py) "tip" alanında ana_yol / tali_yol / orman_yolu
// gönderiyor. Örnek yollar kısa adları (ana/tali/orman), ileride ham OSM
// verisi gelirse diye highway isimleri de tanınıyor.
const YOL_TIPI_ESLEME = {
  ana_yol: "ana", ana: "ana", motorway: "ana", trunk: "ana", primary: "ana",
  tali_yol: "tali", tali: "tali", secondary: "tali", tertiary: "tali",
  unclassified: "tali", residential: "tali",
  orman_yolu: "orman", orman: "orman", track: "orman", path: "orman"
};

function yolKategorisi(tip) {
  const kategori = YOL_TIPI_ESLEME[(tip || "").toLowerCase()];
  if (!kategori) console.warn("Tanınmayan yol tipi, tali yol sayıldı:", tip);
  return kategori || "tali";
}

function yolCiz(yol) {
  const kategori = yolKategorisi(yol.tip);

  const stiller = {
    ana:   { renk: "#3b82f6", kalinlik: 1.8, kesikli: null },
    tali:  { renk: "#f59e0b", kalinlik: 1.5, kesikli: "3 3" },
    orman: { renk: "#8b5e3c", kalinlik: 1.2, kesikli: "5 5" }
  };
  const stil = stiller[kategori];

  // İnce, hafif koyu dış çizgi — belirginlik için, kalınlığı abartmadan
  L.polyline(yol.koordinatlar, {
    color: "#101820",
    weight: stil.kalinlik + 1.5,
    opacity: 0.6,
    lineCap: "round",
    lineJoin: "round",
    smoothFactor: 1.5
  }).addTo(yolKatmanlari[kategori]);

  // Asıl ince renkli çizgi
  L.polyline(yol.koordinatlar, {
    color: stil.renk,
    weight: stil.kalinlik,
    opacity: 0.9,
    dashArray: stil.kesikli,
    lineCap: "round",
    lineJoin: "round",
    smoothFactor: 1.5
  }).addTo(yolKatmanlari[kategori]);
}

// /yollar zorunlu bounding box istiyor — Muğla/Bodrum bölgesini kapsayan kutu.
const YOL_BBOX = { minLat: 36.60, minLon: 27.30, maxLat: 37.35, maxLon: 29.15 };

// Yollar Overpass'tan geldiği için yavaş; sayfa açılışında değil, kullanıcı
// "Yollar" katmanını ilk açtığında çekiliyor.
let yollarYuklendi = false;

async function yollariGetir() {
  yollarYuklendi = true;
  Durum.kapat("yollar");
  Durum.yuklemeBasla("yollar", "Yol ağı yükleniyor…");
  try {
    const yollar = await Api.yollar(YOL_BBOX);
    if (yollar.length === 0) throw new Error("Bu bölge için yol verisi boş döndü");
    yolKatmanlariniTemizle();
    yollar.forEach(yolCiz);
  } catch (err) {
    console.warn("Yol verisine ulaşılamadı, örnek yollar kullanılıyor:", err.message);
    yolKatmanlariniTemizle();
    mockYollar.forEach(yolCiz);
    Durum.hata("yollar", `Yol verisi alınamadı: ${err.message}. Örnek yollar gösteriliyor.`, yollariGetir);
  } finally {
    Durum.yuklemeBitti("yollar");
  }
}

// --- Arazi eğimi katmanı (arazi.js — SRTM, Sultan'ın dem.py yöntemi) ---
// Haritadaki karolar istekle yüklenir; katman kapalıyken hiç indirme yapılmaz.
const egimKatmani = Arazi.katmanOlustur({ zIndex: 250 });
let egimHataGosterildi = false;
egimKatmani.on("tileerror", () => {
  if (egimHataGosterildi) return;
  egimHataGosterildi = true;
  Durum.hata("egim", "Yükseklik verisinin bir kısmı yüklenemedi; eğim katmanı eksik görünebilir.");
});

// Eğim katmanı açıkken haritada boş bir yere tıklanınca o noktanın
// yüksekliği ve eğimi gösterilir.
map.on("click", async (e) => {
  if (!map.hasLayer(egimKatmani)) return;
  if (rotaPlanlama.seciliyorMu()) return; // tıklama rota noktası seçimi için
  const popup = L.popup({ className: "arazi-popup", maxWidth: 220 })
    .setLatLng(e.latlng)
    .setContent('<div class="arazi-okuma">Arazi bilgisi okunuyor…</div>')
    .openOn(map);
  try {
    const { yukseklik, egim } = await Arazi.noktaBilgisi(e.latlng.lat, e.latlng.lng);
    popup.setContent(`
      <div class="arazi-okuma">
        <strong>${yukseklik} m</strong> yükseklik<br>
        <strong>${egim}°</strong> eğim${egim >= 20 ? " — <span class=\"arazi-uyari\">dik arazi</span>" : ""}
      </div>`);
  } catch {
    popup.setContent('<div class="arazi-okuma">Bu nokta için yükseklik verisi alınamadı.</div>');
  }
});

// --- Model risk haritası (model.js — Sultan'ın risk_model_v1'i) ---
const modelRiski = ModelRiski.olustur(map, {
  degisince: () => {
    lejantGuncelle();
    if (dashboardPaneli.classList.contains("acik")) dashboardModelGuncelle();
  }
});

modelRiski.katman.on("add remove", () => {
  document.getElementById("model-kontrolleri").hidden = !map.hasLayer(modelRiski.katman);
});
document.querySelectorAll('input[name="model-gun"]').forEach(r => {
  r.addEventListener("change", () => modelRiski.gunSec(+r.value));
});
document.getElementById("model-orta-ustu").addEventListener("change", (e) => {
  modelRiski.sadeceOrtaUstuAyarla(e.target.checked);
  lejantGuncelle();
});

// --- Yayılma yönü okları ---
// Her görünen (kümelenmemiş) bölge için yangının yayılacağı yöne bir ok.
// Okun uzunluğu ve rengi yayılma hızını gösterir; hızlı yayılım titreşir.
const yayilmaKatmani = L.layerGroup();
const YAYILMA_STILI = {
  yavas: { uzunluk: 22, renk: "#94a3b8", etiket: "Yavaş" },
  orta: { uzunluk: 32, renk: "#fbbf24", etiket: "Orta" },
  hizli: { uzunluk: 44, renk: "#ef4444", etiket: "Hızlı" }
};

function yayilmaOku(ozellikler) {
  const stil = YAYILMA_STILI[ozellikler.yayilma_hizi] || YAYILMA_STILI.orta;
  const yon = yayilmaYonu(ozellikler.yangin_yonu_derece);
  const boyut = stil.uzunluk * 2 + 12; // ok merkezden dışarı çıkar
  const m = boyut / 2;
  return L.marker([ozellikler.lat, ozellikler.lon], {
    interactive: false,
    keyboard: false,
    zIndexOffset: -500,
    icon: L.divIcon({
      className: "",
      iconSize: [boyut, boyut],
      iconAnchor: [m, m],
      html: `
        <svg class="yayilma-oku yayilma-${ozellikler.yayilma_hizi || "orta"}" width="${boyut}" height="${boyut}"
             viewBox="0 0 ${boyut} ${boyut}" style="transform: rotate(${yon}deg)" aria-hidden="true">
          <line x1="${m}" y1="${m - 9}" x2="${m}" y2="${m - stil.uzunluk + 6}" stroke="${stil.renk}" stroke-width="2.5" stroke-linecap="round"/>
          <path d="M ${m - 6} ${m - stil.uzunluk + 8} L ${m} ${m - stil.uzunluk} L ${m + 6} ${m - stil.uzunluk + 8} Z" fill="${stil.renk}"/>
        </svg>`
    })
  });
}

function yayilmaOklariniCiz() {
  yayilmaKatmani.clearLayers();
  if (!map.hasLayer(clusterGrup)) return;
  tumMarkerlar.forEach(({ marker, ozellikler }) => {
    if (ozellikler.yangin_yonu_derece == null) return;
    if (!clusterGrup.hasLayer(marker)) return;                    // filtrelenmiş
    if (clusterGrup.getVisibleParent(marker) !== marker) return;  // kümenin içinde
    yayilmaOku(ozellikler).addTo(yayilmaKatmani);
  });
}

clusterGrup.on("animationend", yayilmaOklariniCiz);
map.on("zoomend", yayilmaOklariniCiz);
clusterGrup.on("add remove", yayilmaOklariniCiz);

// Header'daki "Hızlı yayılım" uyarısı: tıklanınca o bölgelere yakınlaşır
function hizliYayilimUyarisiniGuncelle() {
  const hizlilar = tumMarkerlar.filter(({ ozellikler }) => ozellikler.yayilma_hizi === "hizli");
  const buton = document.getElementById("hizli-yayilim-uyari");
  document.getElementById("stat-hizli").textContent = hizlilar.length;
  buton.hidden = hizlilar.length === 0;
}

document.getElementById("hizli-yayilim-uyari").addEventListener("click", () => {
  const hizlilar = tumMarkerlar.filter(({ ozellikler }) => ozellikler.yayilma_hizi === "hizli");
  if (!hizlilar.length) return;
  const sinir = L.latLngBounds(hizlilar.map(({ marker }) => marker.getLatLng()));
  map.fitBounds(sinir.pad(0.4), { maxZoom: 12 });
});

// --- Pilot senaryolar (senaryo.js) ---
const senaryoPaneli = document.getElementById("senaryo-paneli");
const senaryoToggle = document.getElementById("senaryo-toggle");
const senaryo = Senaryo.olustur(map, { degisince: senaryoDegisti });
const rotaPlanlama = RotaPlanlama.olustur(map, senaryo);
const simulasyon = Simulasyon.olustur(map, { degisince: simulasyonCubugunuGuncelle });

// --- Simülasyon oynatma çubuğu ---
function simulasyonCubugunuGuncelle(o) {
  const cubuk = document.getElementById("simulasyon-cubugu");
  cubuk.hidden = !o;
  // Senaryo seçili değilken simülasyonu başlatma butonu görünür kalsın
  document.getElementById("simulasyon-davet").hidden = !!o;
  document.body.classList.toggle("simulasyon-acik", !!o);
  document.body.classList.toggle("simulasyon-ilerledi", !!o && o.zaman > 0.5);
  if (!o) return;
  const buton = document.getElementById("sim-oynat");
  buton.textContent = o.oynuyor ? "❚❚" : (o.zaman >= o.sure ? "↺" : "▶");
  buton.setAttribute("aria-label", o.oynuyor ? "Duraklat" : o.zaman >= o.sure ? "Baştan oynat" : "Simülasyonu oynat");
  const dk = Math.round(o.zaman);
  document.getElementById("sim-zaman").textContent = dk >= 60 ? `T+${Math.floor(dk / 60)} sa ${dk % 60} dk` : `T+${dk} dk`;
  const kaydirici = document.getElementById("sim-kaydirici");
  if (document.activeElement !== kaydirici) kaydirici.value = dk;
  const parcalar = [];
  if (o.itfaiyeKalan != null) parcalar.push(o.itfaiyeKalan > 0 ? `🚒 varışa ${o.itfaiyeKalan} dk` : "🚒 müdahalede");
  if (o.alanSayisi) {
    parcalar.push(`<b class="sim-yesil">✓ ${o.sayim.tahliye}</b> tahliye`);
    parcalar.push(`<b class="sim-kirmizi">! ${o.sayim.ulasti}</b> yangın ulaştı`);
  }
  document.getElementById("sim-ozet").innerHTML = parcalar.join(" · ");
}

// Tek tıkla: dinamik senaryoyu yükle ve simülasyonu oynat
document.getElementById("simulasyon-davet").addEventListener("click", async () => {
  await senaryoSec("dinamik_ruzgar_donusu");
  if (senaryo.aktif()) simulasyon.oynat();
});

document.getElementById("sim-oynat").addEventListener("click", () => {
  const o = simulasyon.ozet();
  if (!o) return;
  if (o.oynuyor) simulasyon.durdur(); else simulasyon.oynat();
});
document.getElementById("sim-kaydirici").addEventListener("input", (e) => {
  simulasyon.durdur();
  simulasyon.zamanAyarla(+e.target.value);
});
document.querySelectorAll('input[name="sim-hiz"]').forEach(r =>
  r.addEventListener("change", () => simulasyon.hizAyarla(+r.value)));

function senaryoKatmanlariniGoster(goster) {
  [["senaryo-tehdit", senaryo.katmanlar.tehdit], ["senaryo-yayilim", senaryo.katmanlar.yayilim], ["kritik-alanlar", senaryo.katmanlar.kritik], ["senaryo-rotalar", senaryo.katmanlar.rotalar]]
    .forEach(([ad, katman]) => {
      const kutu = document.querySelector(`#filtre-paneli input[data-katman="${ad}"]`);
      if (goster && kutu.checked) map.addLayer(katman);
      if (!goster) map.removeLayer(katman);
    });
  document.getElementById("senaryo-katman-ipucu").hidden = goster;
}

function senaryoPaneliniAc(ac = true) {
  senaryoPaneli.classList.toggle("acik", ac);
  senaryoToggle.setAttribute("aria-expanded", String(ac));
  if (ac) {
    dashboardPaneli.classList.remove("acik");
    senaryoSecicisiniCiz();
  }
}

async function senaryoSecicisiniCiz() {
  const kutu = document.getElementById("senaryo-secici");
  let liste;
  try {
    liste = await senaryo.listeGetir();
  } catch (err) {
    kutu.innerHTML = `<p class="senaryo-hata">Senaryolar alınamadı: ${htmlKacis(err.message)}</p>
      <button type="button" class="durum-buton" id="senaryo-tekrar">Tekrar dene</button>`;
    document.getElementById("senaryo-tekrar").addEventListener("click", senaryoSecicisiniCiz);
    return;
  }
  const aktifId = senaryo.aktif()?.id;
  const canliKart = `
      <button type="button" class="senaryo-kart canli${aktifId === senaryo.CANLI_ID ? " secili" : ""}" role="radio"
              aria-checked="${aktifId === senaryo.CANLI_ID}" data-canli>
        <strong><span class="canli-nokta" aria-hidden="true"></span>Canlı</strong>
        <span>Pilot bölgedeki gerçek FIRMS yangın noktaları</span>
      </button>`;
  kutu.innerHTML = canliKart + liste.map(s => {
    const [ad, aciklama] = s.baslik.split(" — ");
    return `
      <button type="button" class="senaryo-kart${s.id === aktifId ? " secili" : ""}" role="radio"
              aria-checked="${s.id === aktifId}" data-senaryo="${htmlKacis(s.id)}">
        <strong>${htmlKacis(ad)}</strong>
        ${aciklama ? `<span>${htmlKacis(aciklama)}</span>` : ""}
      </button>`;
  }).join("") + (aktifId ? `<button type="button" class="senaryo-temizle" id="senaryo-temizle">Senaryoyu kapat</button>` : "");

  kutu.querySelectorAll("[data-senaryo]").forEach(b => b.addEventListener("click", () => senaryoSec(b.dataset.senaryo)));
  kutu.querySelector("[data-canli]").addEventListener("click", canliModuSec);
  document.getElementById("senaryo-temizle")?.addEventListener("click", () => senaryo.kapat());
}

async function senaryoSec(id) {
  Durum.kapat("senaryo");
  Durum.yuklemeBasla("senaryo", "Senaryo hesaplanıyor…");
  try {
    await senaryo.sec(id);
  } catch (err) {
    Durum.hata("senaryo", `Senaryo yüklenemedi: ${err.message}`, () => senaryoSec(id));
  } finally {
    Durum.yuklemeBitti("senaryo");
  }
}

// --- Dashboard: tahliye öncelik tablosu (seçili senaryo) ---
function dashboardTahliyeGuncelle() {
  const kutu = document.getElementById("dash-tahliye");
  const aktif = senaryo.aktif();
  if (!aktif) {
    kutu.innerHTML = '<p class="dash-model-not">Bir pilot senaryo seçildiğinde tahliye öncelik sırası burada görünür (Senaryolar).</p>';
    return;
  }
  const ilk = aktif.ozet.kritikler.filter(k => k.durum !== "IZLE").slice(0, 6);
  const sayim = aktif.ozet.sayim;
  kutu.innerHTML = `
    <div class="dash-model-alt">${htmlKacis(aktif.baslik.split(" — ")[0])} · ${sayim.ACIL} acil, ${sayim.HAZIRLIK} hazırlık</div>
    <table class="rota-tablo tahliye-tablo">
      <thead><tr><th scope="col">#</th><th scope="col" style="text-align:left">Alan</th><th scope="col">Durum</th><th scope="col">Pay</th></tr></thead>
      <tbody>${ilk.map(k => {
        const d = Senaryo.DURUM[k.durum];
        return `<tr data-sira="${k.sira}" tabindex="0">
          <td>${k.sira}</td>
          <th scope="row">${htmlKacis(Senaryo.alanAdi(k))}</th>
          <td><span class="durum-rozet" style="background:${d.renk}">${d.etiket}</span></td>
          <td class="${(k.guvenlik_payi_dk ?? 0) < 0 ? "negatif" : ""}">${Senaryo.dk(k.guvenlik_payi_dk)}</td>
        </tr>`;
      }).join("") || '<tr><td colspan="4">Acil veya hazırlık gerektiren alan yok.</td></tr>'}</tbody>
    </table>
    <p class="dash-model-not">Pay: yangın varmadan önce hazırlık + tahliye sonrası kalan süre.</p>`;
  kutu.querySelectorAll("tr[data-sira]").forEach(tr => {
    const git = () => senaryo.kritikAlanaGit(+tr.dataset.sira);
    tr.addEventListener("click", git);
    tr.addEventListener("keydown", e => { if (e.key === "Enter") git(); });
  });
}

async function canliModuSec() {
  Durum.kapat("senaryo");
  Durum.yuklemeBasla("senaryo", "Pilot bölgedeki gerçek yangınlar yükleniyor…");
  try {
    await senaryo.canliSec();
  } catch (err) {
    if (err.durumKodu === 404) {
      Durum.bilgi("senaryo", "Marmaris pilot bölgesinde şu an aktif yangın kaydı yok. Demo için bir senaryo seçin.");
    } else {
      Durum.hata("senaryo", `Canlı veriler alınamadı: ${err.message}`, canliModuSec);
    }
  } finally {
    Durum.yuklemeBitti("senaryo");
  }
}

function senaryoDegisti(aktif) {
  tahliyeListesiTumu = false;
  if (!aktif?.degisim) senaryoOynatmayiDurdur();
  // Planlanan rota senaryoya bağlı — senaryo değişince sıfırla, "Rotalar" katmanıyla birlikte görünsün
  rotaPlanlama.temizle();
  if (aktif) senaryo.katmanlar.rotalar.addLayer(rotaPlanlama.katman);
  simulasyon.hazirla(aktif);
  if (aktif) map.addLayer(simulasyon.katman); else map.removeLayer(simulasyon.katman);
  senaryoKatmanlariniGoster(!!aktif);
  senaryoSecicisiniCiz();
  senaryoDetayiniCiz(aktif);
  rotaPlanlama.arayuzGuncelle();
  rotaPlanlama.mudahaleNedeniniGoster(aktif);
  dashboardTahliyeGuncelle();
  lejantGuncelle();
}

function senaryoDetayiniCiz(aktif) {
  const kutu = document.getElementById("senaryo-detay");
  if (!aktif) {
    kutu.innerHTML = "";
    return;
  }
  const { ozet } = aktif;
  const yanginHtml = ozet.yanginlar.map(y => `
    <div class="senaryo-yangin-kart">
      <strong>🔥 ${htmlKacis(y.ad || "Yangın")}</strong>
      <div class="senaryo-degerler">
        <div><span>%${Math.round((y.risk ?? 0) * 100)}</span>risk</div>
        <div><span>${y.egim_derece ?? "—"}°</span>eğim</div>
        <div><span>${y.ruzgar_hizi ?? "—"}</span>km/s rüzgar</div>
        <div><span>${y.yayilma_m_sa_bas ? (y.yayilma_m_sa_bas / 1000).toFixed(1) : "—"}</span>km/sa yayılım</div>
      </div>
      <p>Rüzgar ${yonKisaltma(y.ruzgar_yonu ?? 0)}'den esiyor; yangının başı ${yonKisaltma(y.bas_yonu ?? 0)} yönüne ilerliyor.</p>
    </div>`).join("");

  const sayimHtml = Object.entries(Senaryo.DURUM).map(([k, d]) =>
    `<span class="durum-cip" style="--durum-renk:${d.renk}"><strong>${ozet.sayim[k]}</strong> ${d.etiket}</span>`).join("");

  const m = ozet.mudahale;
  const mudahaleHtml = m ? `
    <div class="senaryo-bolum">
      <h4>Müdahale</h4>
      <p class="senaryo-mudahale">${htmlKacis(m.aciklama_metni || `${m.istasyon || "İtfaiye"} → ${Senaryo.km(m.uzunluk_m)}, ${Senaryo.dk(m.sure_dk)}`)}</p>
      <div id="senaryo-rota-neden"></div>
    </div>` : "";

  kutu.innerHTML = `
    <div class="senaryo-bolum">
      <h4>Beklenen davranış</h4>
      <p>${htmlKacis(aktif.beklenen)}</p>
    </div>
    ${aktif.degisim ? dinamikBolumHtml(aktif) : ""}
    ${yanginHtml}
    <div class="senaryo-bolum">
      <h4>Kritik alanlar</h4>
      <div class="durum-cipleri">${sayimHtml}</div>
    </div>
    ${mudahaleHtml}
    <div class="senaryo-bolum">
      <h4>Tahliye öncelik sırası</h4>
      <div class="tahliye-filtre" role="group" aria-label="Haritada gösterilen durumlar">
        ${Object.entries(Senaryo.DURUM).map(([k, d]) => `
          <label class="filtre-cip"><input type="checkbox" data-tahliye-durum="${k}" ${senaryo.gorunenDurumlar().has(k) ? "checked" : ""}><span style="--durum-renk:${d.renk}">${d.etiket}</span></label>`).join("")}
      </div>
      <ol class="tahliye-liste" id="tahliye-liste"></ol>
    </div>`;

  kutu.querySelectorAll('input[name="senaryo-asama"]').forEach(r =>
    r.addEventListener("change", () => { senaryoOynatmayiDurdur(); senaryo.asamaSec(r.value); }));
  document.getElementById("senaryo-oynat")?.addEventListener("click", senaryoOynat);

  kutu.querySelectorAll("[data-tahliye-durum]").forEach(cb => cb.addEventListener("change", () => {
    const secili = [...kutu.querySelectorAll("[data-tahliye-durum]:checked")].map(c => c.dataset.tahliyeDurum);
    senaryo.durumlariGoster(secili);
    tahliyeListesiniCiz(aktif);
  }));
  tahliyeListesiniCiz(aktif);
}

// --- Dinamik senaryo: önce / sonra ---
function dinamikBolumHtml(aktif) {
  const d = aktif.degisim;
  const ruzgarMetni = r => r.yon == null ? "—" : `${r.hiz} km/s, ${yonKisaltma(r.yon)}'den`;
  const planMetni = m => m ? `${htmlKacis(m.istasyon || "İtfaiye")} · ${Senaryo.km(m.uzunluk_m)}, ${Senaryo.dk(m.sure_dk)}` : "—";
  const mo = d.mudahale.once, ms = d.mudahale.sonra;
  let mudahaleNeden = "";
  if (mo && ms) {
    if (mo.istasyon !== ms.istasyon) {
      mudahaleNeden = `Rüzgar yönü değişince yangının arka (rüzgar üstü) tarafı da değişti; artık ${htmlKacis(ms.istasyon)} daha hızlı ve güvenli ulaşıyor.`;
    } else if (Math.abs(mo.uzunluk_m - ms.uzunluk_m) > 50) {
      mudahaleNeden = "Yeni tehdit alanına göre rota yeniden hesaplandı.";
    } else {
      mudahaleNeden = "Müdahale rotası aynı kaldı.";
    }
    if (mo.maks_tehdit != null && ms.maks_tehdit != null) {
      mudahaleNeden += ` Rota üzerindeki en yüksek yangın tehdidi %${Math.round(mo.maks_tehdit * 100)} → %${Math.round(ms.maks_tehdit * 100)}.`;
    }
  }
  const sayimMetni = sy => `${sy.ACIL} acil · ${sy.HAZIRLIK} hazırlık`;
  const alanlarHtml = d.alanlar.map(k => {
    const once = Senaryo.DURUM[k.onceki_durum], sonra = Senaryo.DURUM[k.durum];
    return `<li><span>${htmlKacis(Senaryo.alanAdi(k))}</span>
      <span class="durum-gecis"><b style="color:${once.renk}">${once.etiket}</b> → <b style="color:${sonra.renk}">${sonra.etiket}</b></span></li>`;
  }).join("");

  return `
    <div class="senaryo-bolum dinamik-bolum">
      <h4>Zaman</h4>
      <div class="dinamik-kontrol">
        <div class="segment" role="radiogroup" aria-label="Senaryo aşaması">
          <label><input type="radio" name="senaryo-asama" value="once" ${aktif.asama === "once" ? "checked" : ""}><span>Şimdi</span></label>
          <label><input type="radio" name="senaryo-asama" value="sonra" ${aktif.asama === "sonra" ? "checked" : ""}><span>1 saat sonra</span></label>
        </div>
        <button type="button" id="senaryo-oynat" class="durum-buton">${senaryoOynatmaZamanlayici ? "Durdur" : "▶ Oynat"}</button>
      </div>
      <h4>1 saatte ne değişti?</h4>
      <ul class="degisim-liste">
        <li><span>Rüzgar</span><span>${ruzgarMetni(d.ruzgar.once)} → <b>${ruzgarMetni(d.ruzgar.sonra)}</b></span></li>
        ${d.yeniYanginlar.map(y => `<li><span>Yeni yangın</span><span><b>${htmlKacis(y.ad)}</b></span></li>`).join("")}
        <li><span>Kritik alanlar</span><span>${sayimMetni(d.sayim.once)} → <b>${sayimMetni(d.sayim.sonra)}</b></span></li>
        <li class="degisim-blok"><span>Müdahale planı</span><span>${planMetni(mo)}<br>→ <b>${planMetni(ms)}</b></span></li>
      </ul>
      ${mudahaleNeden ? `<p class="degisim-neden">${mudahaleNeden}</p>` : ""}
      ${alanlarHtml ? `<h4>Durumu değişen alanlar (${d.alanlar.length})</h4><ul class="degisim-alanlar">${alanlarHtml}</ul>
        <p class="dash-model-not">Haritada beyaz kesikli halkayla işaretli (1 saat sonra görünümünde).</p>` : ""}
    </div>`;
}

// "Oynat": önce şimdiki durumu, birkaç saniye sonra 1 saat sonrasını göster
let senaryoOynatmaZamanlayici = null;

function senaryoOynatmayiDurdur() {
  if (senaryoOynatmaZamanlayici) clearTimeout(senaryoOynatmaZamanlayici);
  senaryoOynatmaZamanlayici = null;
}

function senaryoOynat() {
  if (senaryoOynatmaZamanlayici) {
    senaryoOynatmayiDurdur();
    senaryoDetayiniCiz(senaryo.aktif());
    return;
  }
  senaryoOynatmaZamanlayici = setTimeout(() => {
    senaryoOynatmaZamanlayici = null;
    senaryo.asamaSec("sonra");
  }, 3500);
  senaryo.asamaSec("once");
}

// Kritik alanlar tahliye sırasıyla; haritada gizlenen durumlar listede de gizlenir.
// İlk 12 gösterilir, gerisi "Tümünü göster" ile açılır.
const TAHLIYE_LISTE_ILK = 12;
let tahliyeListesiTumu = false;

function tahliyeListesiniCiz(aktif) {
  const liste = document.getElementById("tahliye-liste");
  if (!liste || !aktif) return;
  const durumlar = senaryo.gorunenDurumlar();
  const kayitlar = aktif.ozet.kritikler.filter(k => durumlar.has(k.durum));
  const gosterilen = tahliyeListesiTumu ? kayitlar : kayitlar.slice(0, TAHLIYE_LISTE_ILK);
  liste.innerHTML = gosterilen.map(k => {
    const d = Senaryo.DURUM[k.durum] || Senaryo.DURUM.IZLE;
    const pay = k.guvenlik_payi_dk;
    return `
      <li>
        <button type="button" data-sira="${k.sira}">
          <span class="tahliye-sira">${k.sira}</span>
          <span class="tahliye-nokta" style="background:${d.renk}" title="${d.etiket}"></span>
          <span class="tahliye-ad">${htmlKacis(Senaryo.alanAdi(k))}<small>${htmlKacis(Senaryo.TIP_ADI[k.tip] || k.tip || "")} · varış ~${Senaryo.dk(k.yangin_varis_dk)}</small></span>
          <span class="tahliye-pay${pay != null && pay < 0 ? " negatif" : ""}" title="Güvenlik payı">${Senaryo.dk(pay)}</span>
        </button>
      </li>`;
  }).join("") || '<li class="tahliye-bos">Seçili durumda alan yok.</li>';
  if (kayitlar.length > TAHLIYE_LISTE_ILK) {
    liste.insertAdjacentHTML("beforeend", `<li class="tahliye-tumu"><button type="button" id="tahliye-tumu">${tahliyeListesiTumu ? "Daha az göster" : `Tümünü göster (${kayitlar.length})`}</button></li>`);
    document.getElementById("tahliye-tumu").addEventListener("click", () => {
      tahliyeListesiTumu = !tahliyeListesiTumu;
      tahliyeListesiniCiz(aktif);
    });
  }
  liste.querySelectorAll("[data-sira]").forEach(b => b.addEventListener("click", () => senaryo.kritikAlanaGit(+b.dataset.sira)));
}

senaryoToggle.addEventListener("click", () => senaryoPaneliniAc(!senaryoPaneli.classList.contains("acik")));
document.getElementById("senaryo-kapat").addEventListener("click", () => senaryoPaneliniAc(false));

// --- Katman Grupları ve Haritaya Başlangıçta Ekleme ---
const riskNoktalari = clusterGrup; 

// Sadece Risk Noktaları varsayılan açık; Yollar, Heatmap ve Rota
// kullanıcı Katmanlar panelinden manuel açana kadar haritaya
// eklenmiyor — ilk açılışta sade bir görünüm için.
riskNoktalari.addTo(map);
yayilmaKatmani.addTo(map);

// --- Harita lejantı ---
// Her bölüm yalnızca ilgili katman haritadayken gösterilir. Yeni bir katman
// eklendiğinde buraya bir bölüm eklemek yeterli.
const lejantBolumleri = [
  {
    aktifMi: () => map.hasLayer(riskNoktalari),
    html: () => `
      <strong>Risk Seviyesi</strong>
      <div class="lejant-satir"><span class="lejant-renk kritik"></span>Kritik (≥ %80)</div>
      <div class="lejant-satir"><span class="lejant-renk yuksek"></span>Yüksek (%50–80)</div>
      <div class="lejant-satir"><span class="lejant-renk orta"></span>Orta (%20–50)</div>
      <div class="lejant-satir"><span class="lejant-renk dusuk"></span>Düşük (&lt; %20)</div>`
  },
  {
    aktifMi: () => map.hasLayer(heatmapKatmani),
    html: () => `
      <strong>Risk Yoğunluğu</strong>
      <div class="lejant-gradyan" style="background: linear-gradient(90deg, #3b82f6, #eab308, #f97316, #dc2626)"></div>
      <div class="lejant-gradyan-etiket"><span>Düşük</span><span>Kritik</span></div>`
  },
  {
    aktifMi: () => map.hasLayer(yayilmaKatmani),
    html: () => `
      <strong>Yayılma Yönü ve Hızı</strong>
      ${Object.values(YAYILMA_STILI).map(s => `<div class="lejant-satir"><span class="lejant-ok" style="width:${Math.round(s.uzunluk / 2)}px; background:${s.renk}; color:${s.renk}"></span>${s.etiket}</div>`).join("")}
      <div class="lejant-not">Ok, rüzgarın ittiği yönü gösterir</div>`
  },
  {
    aktifMi: () => map.hasLayer(modelRiski.katman),
    html: () => modelRiski.lejantHtml()
  },
  {
    aktifMi: () => map.hasLayer(egimKatmani),
    html: () => `
      <strong>Arazi Eğimi</strong>
      ${Arazi.SINIFLAR.map(s => `<div class="lejant-satir"><span class="lejant-kare" style="background: rgba(${s.renk.join(",")}, ${Math.min(s.alfa + 0.2, 1)})"></span>${s.etiket}</div>`).join("")}
      <div class="lejant-not">Kaynak: SRTM 30 m · Tıkla: nokta bilgisi</div>`
  },
  {
    aktifMi: () => Object.values(yolKatmanlari).some(k => map.hasLayer(k)),
    html: () => {
      const satirlar = [
        ["ana", "Ana yol"], ["tali", "Tali yol"], ["orman", "Orman yolu"]
      ].filter(([tur]) => map.hasLayer(yolKatmanlari[tur]))
        .map(([tur, ad]) => `<div class="lejant-satir"><span class="yol-cizgi ${tur}"></span>${ad}</div>`)
        .join("");
      return `<strong>Yollar</strong>${satirlar}`;
    }
  },
  {
    aktifMi: () => !!senaryo.aktif() && Object.values(senaryo.katmanlar).some(k => map.hasLayer(k)),
    html: () => senaryo.lejantHtml() + `
      <div class="lejant-satir"><span class="lejant-sim tahliye">✓</span>Simülasyon: tahliye edildi</div>
      <div class="lejant-satir"><span class="lejant-sim ulasti">!</span>Simülasyon: yangın önce ulaştı</div>
      <div class="lejant-satir"><span class="lejant-sim arac"></span>Tahliye aracı</div>` + (rotaPlanlama.katman.getLayers().length > 2
      ? '<div class="lejant-satir"><span class="yol-cizgi" style="background:#c084fc"></span>Planlanan rota (A → B)</div>'
      : "")
  }
];

// Lejant açılıp kapanabilir; dar ekranda haritayı kapatmasın diye kapalı başlar.
let lejantKapali = window.matchMedia("(max-width: 640px)").matches;

function lejantGuncelle() {
  const kutu = document.getElementById("harita-lejant");
  const icerik = lejantBolumleri
    .filter(b => b.aktifMi())
    .map(b => `<div class="lejant-bolum">${b.html()}</div>`)
    .join("");
  if (!icerik) {
    kutu.innerHTML = "";
    return;
  }
  kutu.classList.toggle("kapali", lejantKapali);
  kutu.innerHTML = `
    <button type="button" class="lejant-baslik" aria-expanded="${!lejantKapali}" aria-controls="lejant-icerik">
      Harita açıklaması <span aria-hidden="true">${lejantKapali ? "▸" : "▾"}</span>
    </button>
    <div class="lejant-icerik" id="lejant-icerik" ${lejantKapali ? "hidden" : ""}>${icerik}</div>`;
  kutu.querySelector(".lejant-baslik").addEventListener("click", () => {
    lejantKapali = !lejantKapali;
    lejantGuncelle();
  });
}

// --- Katman checkbox'ları (artık filtre panelinin içinde) ---
const katmanEslesme = {
  "risk-noktalari": riskNoktalari,
  "yol-ana": yolKatmanlari.ana,
  "yol-tali": yolKatmanlari.tali,
  "yol-orman": yolKatmanlari.orman,
  "heatmap": heatmapKatmani,
  "egim": egimKatmani,
  "yayilma": yayilmaKatmani,
  "model": modelRiski.katman,
  "senaryo-tehdit": senaryo.katmanlar.tehdit,
  "senaryo-yayilim": senaryo.katmanlar.yayilim,
  "kritik-alanlar": senaryo.katmanlar.kritik,
  "senaryo-rotalar": senaryo.katmanlar.rotalar
};

document.querySelectorAll('#filtre-paneli input[data-katman]').forEach((checkbox) => {
  checkbox.addEventListener("change", () => {
    const katman = katmanEslesme[checkbox.dataset.katman];
    if (!katman) return;
    if (checkbox.checked && checkbox.dataset.katman.startsWith("yol-") && !yollarYuklendi) {
      yollariGetir();
    }
    const senaryoKatmani = Object.values(senaryo.katmanlar).includes(katman);
    if (checkbox.checked && senaryoKatmani && !senaryo.aktif()) {
      // Senaryo seçilmeden bu katmanlar boş — kullanıcıyı senaryo paneline yönlendir
      senaryoPaneliniAc(true);
    } else if (checkbox.checked) {
      map.addLayer(katman);
    } else {
      map.removeLayer(katman);
    }
    lejantGuncelle();
  });
});

// Filtre panelini aç/kapat
const filtreToggle = document.getElementById("filtre-toggle");
const filtrePaneli = document.getElementById("filtre-paneli");

filtreToggle.addEventListener("click", () => {
  filtrePaneli.classList.toggle("acik");
});

// Popup açık mı takibi — dışarı tıklama önceliğini belirlemek için kullanılıyor.
let popupAcikMi = false;

// Dışarı tıklama: capture fazında çalışıyor ki Leaflet kendi popup kapatma
// mantığını çalıştırmadan ÖNCE biz "popup açık mıydı" bilgisini yakalayalım.
document.addEventListener('click', (e) => {
  // Filtre paneli, dashboard paneli veya bunların toggle butonlarına tıklandıysa dokunma
  if (
    filtrePaneli.contains(e.target) ||
    filtreToggle.contains(e.target) ||
    dashboardPaneli.contains(e.target) ||
    dashboardToggle.contains(e.target) ||
    senaryoPaneli.contains(e.target) ||
    senaryoToggle.contains(e.target) ||
    Durum.icerir(e.target)
  ) return;

  // Popup içine tıklandıysa dokunma
  if (e.target.closest('.leaflet-popup')) return;

  // Marker'a (veya cluster'a) tıklandıysa dokunma —
  // popup kendi açılsın, panel açıksa öylece kalsın.
  if (e.target.closest('.leaflet-marker-icon')) return;

  // Popup açıksa: SADECE popup'ı kapat, panele dokunma.
  if (popupAcikMi) {
    map.closePopup();
    return;
  }

  // Popup kapalıysa: paneller açıksa kapat.
  filtrePaneli.classList.remove('acik');
  dashboardPaneli.classList.remove('acik');
}, true);

// --- Filtreler ---
// Risk kategorisi + detaylı filtreler (kritik alan çevresi, yayılma hızı,
// min. öncelik / tahliye / eğim). Bir alan backend'den boş gelirse:
// ilgili filtre varsayılandaysa bölge gösterilir, filtre daraltılmışsa gizlenir.
const KRITIK_ALAN_ONCELIK_ESIGI = 0.9; // hastane 1.0, huzurevi 0.95, okul 0.9 (hesaplamalar.py)

function filtreDurumuOku() {
  const panel = document.getElementById("filtre-paneli");
  const secili = (secici, alan) =>
    [...panel.querySelectorAll(secici)].filter(cb => cb.checked).map(cb => cb.dataset[alan]);
  return {
    kategoriler: secili("input[data-risk]", "risk"),
    yayilmaHizlari: secili("input[data-yayilma]", "yayilma"),
    yayilmaTumu: panel.querySelectorAll("input[data-yayilma]:not(:checked)").length === 0,
    sadeceKritikAlan: document.getElementById("filtre-kritik-alan").checked,
    minOncelik: +document.getElementById("filtre-oncelik").value / 100,
    minTahliye: +document.getElementById("filtre-tahliye").value / 100,
    minEgim: +document.getElementById("filtre-egim").value
  };
}

function enAz(deger, esik) {
  if (esik <= 0) return true;
  return typeof deger === "number" && deger >= esik;
}

function bolgeFiltredenGeciyor(ozellikler, kategori, f) {
  // Risk skoru eksik bölgeler (gri) risk kategorisi filtresine takılmaz
  if (kategori !== "veri-yok" && !f.kategoriler.includes(kategori)) return false;
  if (!f.yayilmaTumu && !f.yayilmaHizlari.includes(ozellikler.yayilma_hizi)) return false;
  const oncelikEsigi = Math.max(f.minOncelik, f.sadeceKritikAlan ? KRITIK_ALAN_ONCELIK_ESIGI : 0);
  return enAz(ozellikler.oncelik_skoru, oncelikEsigi)
    && enAz(ozellikler.tahliye_skoru, f.minTahliye)
    && enAz(ozellikler.egim_derece, f.minEgim);
}

function detayliFiltreVarsayilanMi(f) {
  return f.yayilmaTumu && !f.sadeceKritikAlan && f.minOncelik === 0 && f.minTahliye === 0 && f.minEgim === 0;
}

function filtreleriUygula() {
  const f = filtreDurumuOku();

  document.getElementById("deger-oncelik").textContent = `%${Math.round(f.minOncelik * 100)}`;
  document.getElementById("deger-tahliye").textContent = `%${Math.round(f.minTahliye * 100)}`;
  document.getElementById("deger-egim").textContent = `${f.minEgim}°`;

  clusterGrup.clearLayers();
  const gecenler = tumMarkerlar.filter(({ ozellikler, kategori }) => bolgeFiltredenGeciyor(ozellikler, kategori, f));
  clusterGrup.addLayers(gecenler.map(({ marker }) => marker));

  const varsayilan = detayliFiltreVarsayilanMi(f) && f.kategoriler.length === 4;
  document.getElementById("filtre-sifirla").hidden = varsayilan;
  document.getElementById("filtre-ozet").textContent = varsayilan
    ? ""
    : `${tumMarkerlar.length} bölgeden ${gecenler.length} tanesi gösteriliyor.`;

  filtreSayilariniGuncelle();
  yayilmaOklariniCiz();
}

function filtreleriSifirla() {
  const panel = document.getElementById("filtre-paneli");
  panel.querySelectorAll("input[data-risk], input[data-yayilma]").forEach(cb => { cb.checked = true; });
  document.getElementById("filtre-kritik-alan").checked = false;
  ["filtre-oncelik", "filtre-tahliye", "filtre-egim"].forEach(id => { document.getElementById(id).value = 0; });
  filtreleriUygula();
}

document.querySelectorAll(
  "#filtre-paneli input[data-risk], #filtre-paneli input[data-yayilma], #filtre-kritik-alan"
).forEach(cb => cb.addEventListener("change", filtreleriUygula));
document.querySelectorAll("#filtre-paneli .filtre-kaydirici")
  .forEach(k => k.addEventListener("input", filtreleriUygula));
document.getElementById("filtre-sifirla").addEventListener("click", filtreleriSifirla);

// Popup'taki tek bir skor satırı (etiket + yüzde + ilerleme çubuğu).
// Değer yoksa "—" yazar, çubuk boş kalır.
function skorSatiri(etiket, deger, sinif) {
  const varMi = typeof deger === "number" && !Number.isNaN(deger);
  const yuzde = varMi ? Math.round(Math.min(Math.max(deger, 0), 1) * 100) : 0;
  return `
          <div class="score-item">
            <div class="score-label">
              <span>${etiket}</span>
              <span class="score-value ${sinif}">${varMi ? yuzde + "%" : "—"}</span>
            </div>
            <div class="progress-bar">
              <div class="progress-fill ${sinif}" style="width: ${yuzde}%"></div>
            </div>
          </div>`;
}

function popupIcerigi(bolge, kategori) {
  const riskMetni = { yuksek: 'YÜKSEK', kritik: 'KRİTİK', orta: 'ORTA', dusuk: 'DÜŞÜK', 'veri-yok': 'VERİ YOK' };
  const yuzde = (deger) => typeof deger === 'number' ? Math.round(deger * 100) : null;
  const riskYuzde = yuzde(bolge.risk_skoru);
  const altBaslikMetni = {
    yuksek: 'Tahliye önceliği yüksek · Kritik alanlara yakın',
    kritik: 'Tahliye önceliği çok yüksek · Yakından izlenmeli',
    orta: 'Yakından izlenmeli · Müdahale hazırlığı önerilir',
    dusuk: 'Şu an düşük öncelikli · Rutin takip yeterli',
    'veri-yok': 'Risk skoru hesaplanamadı · Veri bekleniyor'
  };
  const headerClass = kategori === 'orta' ? 'risk-orta'
  : kategori === 'dusuk' ? 'risk-dusuk'
  : kategori === 'kritik' ? 'risk-kritik'
  : kategori === 'yuksek' ? 'risk-yuksek'
  : '';
  const progressClass = kategori;

  const dakikaOnce = bolge.guncelleme_zamani
    ? Math.floor((new Date() - new Date(bolge.guncelleme_zamani)) / 60000)
    : null;
  const zamanMetni = dakikaOnce == null ? '' : (dakikaOnce < 1 ? 'Az önce' : `${dakikaOnce} dk önce`);


  const araziHTML = `
  <div class="saha-kosullari">
    <h4>Saha Koşulları</h4>
    <div class="saha-grid">
      <div class="saha-item">
        <div class="saha-ust">
          <i data-lucide="compass" class="saha-icon"></i>
          <span class="saha-value">${bolge.yangin_yonu_derece != null ? ruzgarYonuMetni(bolge.yangin_yonu_derece) : '—'}</span>
        </div>
        <span class="saha-label">Rüzgar (geldiği yön)</span>
        ${bolge.yangin_yonu_derece != null ? `<span class="yayilma-yonu-alt">Yayılma → ${yonKisaltma(yayilmaYonu(bolge.yangin_yonu_derece))}</span>` : ''}
      </div>
      <div class="saha-item">
        <div class="saha-ust">
          <i data-lucide="wind" class="saha-icon"></i>
          <span class="saha-value">${yayilmaHiziMetni(bolge.yayilma_hizi)}</span>
        </div>
        <span class="saha-label">Yayılma Hızı</span>
      </div>
      <div class="saha-item saha-alt-satir">
        <div class="saha-ust">
          <i data-lucide="mountain" class="saha-icon"></i>
          <span class="saha-value">${bolge.yukseklik_metre ?? '—'} m</span>
        </div>
        <span class="saha-label">Yükseklik</span>
      </div>
      <div class="saha-item saha-alt-satir">
        <div class="saha-ust">
          <i data-lucide="triangle" class="saha-icon"></i>
          <span class="saha-value">${bolge.egim_derece ?? '—'}°</span>
        </div>
        <span class="saha-label">Eğim</span>
        <span class="dem-egim" data-lat="${bolge.lat}" data-lon="${bolge.lon}" title="Aynı noktanın SRTM 30 m DEM'den hesaplanan eğimi (5 noktalı API yöntemiyle karşılaştırma)">DEM: …</span>
      </div>
    </div>
  </div>
`;

  return `
    <div class="custom-popup">
      <div class="popup-header ${headerClass}">
  <div class="popup-header-top">
    <span class="header-icon-wrap"><i data-lucide="flame" class="header-icon"></i></span>
      <h3>${htmlKacis(bolgeAdi(bolge))}</h3>
  </div>
  <span class="risk-badge">${riskMetni[kategori]}${riskYuzde == null ? '' : ` · %${riskYuzde}`}</span>
  <p class="popup-subtitle">${altBaslikMetni[kategori]}</p>
  ${bolge.yayilma_hizi === 'hizli' ? '<span class="hizli-rozet">⚠ Hızlı yayılım</span>' : ''}
</div>

      <div class="popup-body">
        <div class="risk-scores">
          ${skorSatiri("Risk Skoru", bolge.risk_skoru, progressClass)}
          ${skorSatiri("Öncelik Skoru", bolge.oncelik_skoru, progressClass)}
          ${skorSatiri("Tahliye Skoru", bolge.tahliye_skoru, progressClass)}
        </div>

        ${araziHTML}

        <div class="model-degerlendirme" data-lat="${bolge.lat}" data-lon="${bolge.lon}">
          <h4>Model Değerlendirmesi</h4>
          <div class="model-degerlendirme-icerik">Yükleniyor…</div>
        </div>

        <div class="last-update">${zamanMetni}</div>
      </div>
    </div>
  `;
}

// Popup her açıldığında Lucide ikonlarını render et + açık olduğunu işaretle
map.on('popupopen', (e) => {
  popupAcikMi = true;
  lucide.createIcons();
  demEgiminiDoldur(e.popup.getElement());
  modelDegerlendirmesiniDoldur(e.popup.getElement());
  const buraya = e.popup.getElement()?.querySelector(".rota-buraya");
  if (buraya) {
    buraya.addEventListener("click", () => {
      map.closePopup();
      senaryoPaneliniAc(true);
      rotaPlanlama.hedefAyarla(+buraya.dataset.lat, +buraya.dataset.lon, buraya.dataset.ad);
    });
  }
});

// Popup'taki "Model Değerlendirmesi" — /risk (model_v1, kapsam dışıysa kural
// tabanlı yedek ve nedeni).
async function modelDegerlendirmesiniDoldur(kok) {
  const alan = kok && kok.querySelector(".model-degerlendirme");
  if (!alan) return;
  const icerik = alan.querySelector(".model-degerlendirme-icerik");
  try {
    const r = await ModelRiski.noktaDegerlendirmesi(alan.dataset.lat, alan.dataset.lon);
    const { ana, alt } = ModelRiski.degerlendirmeMetni(r);
    icerik.innerHTML = `<strong>${ana}</strong>${alt ? `<span>${alt}</span>` : ""}`;
  } catch {
    icerik.textContent = "Model servisine ulaşılamadı.";
  }
}

// Popup'taki "DEM: …" alanını doldur — 5 noktalı API eğimi ile DEM eğimini
// yan yana göstermek (Plan, Hafta 7: iki yöntemin karşılaştırılması).
async function demEgiminiDoldur(kok) {
  const alan = kok && kok.querySelector(".dem-egim");
  if (!alan) return;
  try {
    const { egim } = await Arazi.noktaBilgisi(+alan.dataset.lat, +alan.dataset.lon);
    alan.textContent = `DEM: ${egim}°`;
  } catch {
    alan.textContent = "DEM: —";
  }
}

// Popup kapandığında bayrağı sıfırla
map.on('popupclose', () => {
  popupAcikMi = false;
});
window.addEventListener('load', () => {
  setTimeout(() => {
    map.invalidateSize();
  }, 200);
  lucide.createIcons();
});

let dashChart = null;

function istatistikleriGuncelle(istatistik) {
  document.getElementById("dash-kritik-sayi").textContent =
    tumMarkerlar.filter(m => m.kategori === "kritik").length;
  document.getElementById("dash-ortalama-risk").textContent =
    Math.round(istatistik.ortalama_risk * 100) + "%";

  const liste = document.getElementById("dash-kritik-liste");
  liste.innerHTML = "";
  istatistik.en_yuksek_riskli_3.forEach((bolge) => {
    const kategori = riskKategori(bolge.risk_skoru);
    const li = document.createElement("li");
    li.innerHTML = `
      <span class="dash-liste-dot ${kategori}"></span>
      <span class="dash-liste-ad">${htmlKacis(bolgeAdi(bolge))}</span>
      <strong class="dash-liste-yuzde ${kategori}">%${Math.round(bolge.risk_skoru * 100)}</strong>
    `;
    liste.appendChild(li);
  });

  dashGrafigiCiz();
}

function dashGrafigiCiz() {
  const sayilar = { kritik: 0, yuksek: 0, orta: 0, dusuk: 0 };
  tumMarkerlar.forEach(({ kategori }) => {
    if (sayilar[kategori] !== undefined) sayilar[kategori]++;
  });

  const toplam = sayilar.kritik + sayilar.yuksek + sayilar.orta + sayilar.dusuk;
  document.getElementById("dash-chart-toplam").innerHTML = `${toplam}<br><span>Bölge</span>`;

  document.getElementById("rs-dusuk").textContent = `${sayilar.dusuk} (%${toplam ? Math.round(sayilar.dusuk / toplam * 100) : 0})`;
  document.getElementById("rs-orta").textContent = `${sayilar.orta} (%${toplam ? Math.round(sayilar.orta / toplam * 100) : 0})`;
  document.getElementById("rs-yuksek").textContent = `${sayilar.yuksek} (%${toplam ? Math.round(sayilar.yuksek / toplam * 100) : 0})`;
  document.getElementById("rs-kritik").textContent = `${sayilar.kritik} (%${toplam ? Math.round(sayilar.kritik / toplam * 100) : 0})`;

  const ctx = document.getElementById("dash-chart");
  if (dashChart) dashChart.destroy();

  dashChart = new Chart(ctx, {
    type: "doughnut",
    data: {
      labels: ["Kritik", "Yüksek", "Orta", "Düşük"],
      datasets: [{
        data: [sayilar.kritik, sayilar.yuksek, sayilar.orta, sayilar.dusuk],
        backgroundColor: ["#e74c3c", "#e8590c", "#f1c40f", "#2ecc71"],
        borderColor: "#141414",
        borderWidth: 2
      }]
    },
    options: {
      cutout: "68%",
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => `${ctx.label}: ${ctx.raw} bölge`
          }
        }
      }
    }
  });
}

const dashboardToggle = document.getElementById("dashboard-toggle");
const dashboardPaneli = document.getElementById("dashboard-paneli");

// /istatistikler'e ulaşılamazsa (veya harita örnek veriyle çalışıyorsa)
// aynı özet haritadaki bölgelerden hesaplanır — panel ile harita hep tutarlı.
function yerelIstatistik() {
  const riskli = tumMarkerlar
    .map(({ ozellikler }) => ozellikler)
    .filter(b => typeof b.risk_skoru === "number");
  const toplam = riskli.length;
  return {
    toplam_bolge: toplam,
    ortalama_risk: toplam ? riskli.reduce((t, b) => t + b.risk_skoru, 0) / toplam : 0,
    en_yuksek_riskli_3: [...riskli].sort((a, b) => b.risk_skoru - a.risk_skoru).slice(0, 3)
  };
}

async function istatistikleriGetir() {
  if (veriKaynagi === "ornek") {
    istatistikleriGuncelle(yerelIstatistik());
    return;
  }
  Durum.yuklemeBasla("istatistikler", "İstatistikler yükleniyor…");
  try {
    istatistikleriGuncelle(await Api.istatistikler());
    Durum.kapat("istatistikler");
  } catch (err) {
    console.warn("İstatistik servisine ulaşılamadı, haritadaki bölgelerden hesaplanıyor:", err.message);
    istatistikleriGuncelle(yerelIstatistik());
    Durum.hata("istatistikler", "İstatistik servisine ulaşılamadı; değerler haritadaki bölgelerden hesaplandı.", istatistikleriGetir);
  } finally {
    Durum.yuklemeBitti("istatistikler");
  }
}

// --- Dashboard: Risk modeli kartı (/model-karti) + risk haritası özeti ---
let modelKartiOnbellek = null;

function tarihMetni(tarih) {
  return new Date(tarih).toLocaleString("tr-TR", { day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

async function dashboardModelGuncelle() {
  const kutu = document.getElementById("dash-model");
  if (!modelKartiOnbellek) {
    try {
      modelKartiOnbellek = await Api.modelKarti();
    } catch (err) {
      kutu.innerHTML = `<p class="dash-model-bos">Model bilgisine ulaşılamadı (${htmlKacis(err.message)}).</p>`;
      return;
    }
  }
  const k = modelKartiOnbellek;
  const test = k.metrikler_test || {};
  const yillar = k.egitim_yillari || [];
  const ozet = modelRiski.ozet();

  let haritaHtml = `<p class="dash-model-not">Haritada görmek için Katmanlar → <em>Model Risk Haritası</em>.</p>`;
  if (ozet) {
    const satirlar = ModelRiski.SEVIYELER
      .filter(s => ozet.sayim[s.ad] > 0)
      .map(s => `<li><span class="lejant-kare" style="background:${s.renk}"></span>${s.ad}<strong>${ozet.sayim[s.ad]}</strong></li>`)
      .join("");
    haritaHtml = `
      <div class="dash-model-alt">Risk haritası (${ozet.gun === 1 ? "yarın" : "bugün"}) · ${ozet.hucreSayisi} hücre</div>
      <ul class="dash-model-seviyeler">${satirlar}</ul>
      <p class="dash-model-not">Son güncelleme: ${tarihMetni(ozet.alinma)}${ozet.kapsamDisi ? " · <strong>mevsim dışı</strong>, yalnızca bilgi amaçlı" : ""}</p>`;
  }

  kutu.innerHTML = `
    <div class="dash-model-baslik">
      <strong>${htmlKacis(k.model)}</strong>
      <span>${htmlKacis((k.algoritma || "").toUpperCase())} · eğitim ${yillar[0] ?? "?"}–${yillar[yillar.length - 1] ?? "?"}</span>
    </div>
    <div class="dash-model-metrikler">
      <div><span>${test.roc_auc != null ? test.roc_auc.toFixed(2) : "—"}</span>ROC-AUC</div>
      <div><span>${test.lift_ust10 != null ? test.lift_ust10.toFixed(1) + "×" : "—"}</span>Lift @%10</div>
      <div><span>${test.recall_ust10 != null ? "%" + Math.round(test.recall_ust10 * 100) : "—"}</span>Yakalama @%10</div>
    </div>
    <p class="dash-model-not">${k.test_yili ?? ""} test yılı. En riskli %10'luk alarm bütçesi, rastgele seçime göre ${test.lift_ust10 != null ? test.lift_ust10.toFixed(1) : "?"} kat fazla yangın yakalıyor. Kapsam: ${htmlKacis(k.kapsam || "—")}</p>
    <p class="dash-model-not">Model oluşturma: ${k.olusturma ? tarihMetni(k.olusturma) : "—"}</p>
    ${haritaHtml}`;
}

dashboardToggle.addEventListener("click", () => {
  dashboardPaneli.classList.toggle("acik");
  if (dashboardPaneli.classList.contains("acik")) senaryoPaneliniAc(false);
  istatistikleriGetir();
  dashboardModelGuncelle();
  dashboardTahliyeGuncelle();
  lucide.createIcons();
});

// --- Erişilebilirlik: panel butonlarının aria-expanded değeri panelin gerçek
// durumunu yansıtsın (panel nereden açılıp kapanırsa kapansın) + Esc ile kapatma ---
[[filtrePaneli, filtreToggle], [dashboardPaneli, dashboardToggle], [senaryoPaneli, senaryoToggle]]
  .forEach(([panel, buton]) => {
    const yansit = () => buton.setAttribute("aria-expanded", String(panel.classList.contains("acik")));
    new MutationObserver(yansit).observe(panel, { attributes: true, attributeFilter: ["class"] });
    yansit();
  });

document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (popupAcikMi) {
    map.closePopup();
    return;
  }
  const acik = [senaryoPaneli, dashboardPaneli, filtrePaneli].find(p => p.classList.contains("acik"));
  if (!acik) return;
  acik.classList.remove("acik");
  ({ "senaryo-paneli": senaryoToggle, "dashboard-paneli": dashboardToggle, "filtre-paneli": filtreToggle })[acik.id].focus();
});

// --- Periyodik yenileme ---
// Backend hava/risk verisini 30 dakikada bir tazeliyor; arayüz 5 dakikada bir
// kontrol eder. Sekme arka plandaysa veya kullanıcı bir popup okuyorsa o tur
// atlanır (marker'lar yenilenince açık popup kapanmasın diye).
const YENILEME_ARALIGI_MS = 5 * 60 * 1000;

function sonGuncellemeyiYaz() {
  const alan = document.getElementById("son-guncelleme");
  const saat = new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
  alan.textContent = `↻ ${saat}`;
  alan.hidden = false;
}

async function periyodikYenile() {
  if (document.hidden || popupAcikMi) return;
  await bolgeleriYukle();
  await modelRiski.yenile();
  if (dashboardPaneli.classList.contains("acik")) istatistikleriGetir();
}

setInterval(periyodikYenile, YENILEME_ARALIGI_MS);

// --- Başlangıç: tüm sabitler tanımlandıktan sonra veriyi çek ---
bolgeleriYukle();
lejantGuncelle();
