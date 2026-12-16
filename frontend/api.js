// AteşKes — API katmanı
// Backend'le konuşan TEK yer burası. app.js hiçbir yerde doğrudan fetch()
// çağırmaz, adres üretmez; hep Api.xxx() fonksiyonlarını kullanır.
// Böylece:
//   - Backend adresi config.js'te tek satırda değişir (deploy için).
//   - Zaman aşımı ve hata ayrıştırması her istekte aynı şekilde çalışır.
//   - Backend'in 200 koduyla döndürdüğü {"hata": ...} yanıtları da hata sayılır.

const Api = (() => {
  // config.js'teki BACKEND_URL eskiden ".../bolgeler" idi; ikisini de kabul et.
  const TABAN = String(typeof BACKEND_URL === "string" ? BACKEND_URL : "http://localhost:8000")
    .replace(/\/+$/, "")
    .replace(/\/bolgeler$/, "");

  const VARSAYILAN_ZAMAN_ASIMI_MS = 20000;

  class ApiHatasi extends Error {
    // tur: "baglanti" | "zaman_asimi" | "http" | "yanit"
    constructor(mesaj, { tur, durumKodu = null, adres = "" } = {}) {
      super(mesaj);
      this.name = "ApiHatasi";
      this.tur = tur;
      this.durumKodu = durumKodu;
      this.adres = adres;
    }
  }

  function adresOlustur(yol, parametreler) {
    const url = new URL(TABAN + yol);
    Object.entries(parametreler || {}).forEach(([anahtar, deger]) => {
      if (deger !== undefined && deger !== null && deger !== "") {
        url.searchParams.set(anahtar, deger);
      }
    });
    return url.toString();
  }

  // FastAPI hataları {"detail": "..."} veya doğrulama hatasında
  // {"detail": [{msg: ...}]} şeklinde gelir; okunabilir tek bir metne indir.
  function detayMetni(govde) {
    if (!govde) return null;
    if (typeof govde.detail === "string") return govde.detail;
    if (Array.isArray(govde.detail)) return govde.detail.map(d => d.msg).join("; ");
    if (typeof govde.hata === "string") return govde.hata;
    return null;
  }

  async function istek(yol, parametreler, { zamanAsimiMs = VARSAYILAN_ZAMAN_ASIMI_MS } = {}) {
    const adres = adresOlustur(yol, parametreler);
    const denetleyici = new AbortController();
    const zamanlayici = setTimeout(() => denetleyici.abort(), zamanAsimiMs);

    let yanit;
    try {
      yanit = await fetch(adres, { signal: denetleyici.signal });
    } catch (e) {
      if (e.name === "AbortError") {
        throw new ApiHatasi(`Sunucu ${Math.round(zamanAsimiMs / 1000)} saniyede yanıt vermedi`, { tur: "zaman_asimi", adres });
      }
      throw new ApiHatasi("Sunucuya ulaşılamadı", { tur: "baglanti", adres });
    } finally {
      clearTimeout(zamanlayici);
    }

    let govde = null;
    try {
      govde = await yanit.json();
    } catch {
      // JSON olmayan yanıt — aşağıda durum koduna göre karar verilecek
    }

    if (!yanit.ok) {
      const detay = detayMetni(govde);
      throw new ApiHatasi(detay || `Sunucu hatası (${yanit.status})`, { tur: "http", durumKodu: yanit.status, adres });
    }
    if (govde === null) {
      throw new ApiHatasi("Sunucudan geçersiz yanıt geldi", { tur: "yanit", adres });
    }
    // Bazı endpoint'ler hata olduğunda da 200 dönüyor: {"hata": "..."}
    if (typeof govde === "object" && !Array.isArray(govde) && typeof govde.hata === "string") {
      throw new ApiHatasi(govde.hata, { tur: "yanit", durumKodu: yanit.status, adres });
    }
    return govde;
  }

  return {
    TABAN,
    ApiHatasi,
    adresOlustur,

    // /bolgeler her nokta için dış servislere (Open-Meteo, Open-Topo-Data)
    // gidebildiği için ilk çağrı yavaş olabilir — zaman aşımı uzun tutuldu.
    async bolgeler({ limit, minRisk, maxRisk } = {}) {
      const govde = await istek("/bolgeler", { limit, min_risk: minRisk, max_risk: maxRisk }, { zamanAsimiMs: 90000 });
      return Array.isArray(govde) ? govde : (govde.veri || []);
    },

    async istatistikler() {
      return istek("/istatistikler");
    },

    // --- Risk modeli (Sultan, rota_api.py) ---
    // gun: 0 bugün, 1 yarın. Canlı hava verisi çektiği için ~10 sn sürebilir.
    async riskHaritasi(gun = 0) {
      return istek("/risk-haritasi", { gun }, { zamanAsimiMs: 60000 });
    },

    async risk(lat, lon, gun = 0) {
      return istek("/risk", { lat, lon, gun });
    },

    async modelKarti() {
      return istek("/model-karti");
    },

    // --- Pilot bölge: senaryo, rota, tahliye (Sultan, rota_api.py) ---
    // Şu an yalnızca Marmaris pilot bölgesi (bbox dışı istek 400 döner).
    async pilot() {
      return istek("/pilot");
    },

    async senaryolar() {
      return istek("/senaryolar");
    },

    // GeoJSON FeatureCollection; properties.katman: yangin, tahmini_cevre,
    // tahmini_cevre_kotu, rota_mudahale, rota_en_kisa_reddedilen, kritik_alan, rota_tahliye
    async senaryo(id) {
      return istek(`/senaryolar/${encodeURIComponent(id)}`, null, { zamanAsimiMs: 60000 });
    },

    // bas / hedef: [lat, lon]; profil: "itfaiye" | "tahliye"; senaryo boşsa gerçek yangınlar
    async rota(bas, hedef, { profil = "itfaiye", senaryo } = {}) {
      return istek("/rota", {
        bas_lat: bas[0], bas_lon: bas[1], hedef_lat: hedef[0], hedef_lon: hedef[1], profil, senaryo
      }, { zamanAsimiMs: 30000 });
    },

    async mudahale(senaryo) {
      return istek("/mudahale", { senaryo }, { zamanAsimiMs: 30000 });
    },

    async tahliye(senaryo, limit = 30) {
      return istek("/tahliye", { senaryo, limit }, { zamanAsimiMs: 30000 });
    },

    // Yayılım tehdidi ızgarası: { bbox, noktalar: [[lat, lon, tehdit 0-1]], tahmini_cevre_1sa, tahmini_cevre_3sa }
    // senaryo boşsa veritabanındaki gerçek yangınlar (pilotta yoksa 404)
    async tehditIzgarasi(senaryo, adim = 50) {
      return istek("/tehdit-izgarasi", { senaryo, adim }, { zamanAsimiMs: 30000 });
    },

    // bbox: { minLat, minLon, maxLat, maxLon }. Backend Overpass'a 90 sn'ye
    // kadar bekleyebiliyor, o yüzden zaman aşımı biraz daha uzun.
    async yollar(bbox, { egimEkle = false } = {}) {
      const govde = await istek("/yollar", {
        min_lat: bbox.minLat, min_lon: bbox.minLon,
        max_lat: bbox.maxLat, max_lon: bbox.maxLon,
        egim_ekle: egimEkle
      }, { zamanAsimiMs: 100000 });
      return govde.veri || [];
    }
  };
})();
