// AteşKes — Durum bildirimleri (yükleniyor / hata / bilgi)
// Haritanın üst ortasında küçük bir şerit ve "yükleniyor" göstergesi.
// Her veri kaynağı kendi anahtarıyla bildirim açar/kapatır (örn. "bolgeler",
// "yollar"), böylece bir kaynağın hatası diğerinin mesajını silmez.

const Durum = (() => {
  const yuklenenler = new Map(); // anahtar -> metin
  const bildirimler = new Map(); // anahtar -> { tur, mesaj, tekrarDene }

  let gosterge, serit;

  function elemanlariHazirla() {
    if (gosterge) return;
    gosterge = document.getElementById("yukleme-gostergesi");
    serit = document.getElementById("durum-seridi");
  }

  function gostergeCiz() {
    elemanlariHazirla();
    if (yuklenenler.size === 0) {
      gosterge.hidden = true;
      return;
    }
    // En son başlayan yüklemenin metni gösterilir
    const metinler = [...yuklenenler.values()];
    gosterge.querySelector(".yukleme-metin").textContent = metinler[metinler.length - 1];
    gosterge.hidden = false;
  }

  function seritCiz() {
    elemanlariHazirla();
    serit.innerHTML = "";
    bildirimler.forEach(({ tur, mesaj, tekrarDene }, anahtar) => {
      const kutu = document.createElement("div");
      kutu.className = `durum-bildirim durum-${tur}`;
      kutu.setAttribute("role", tur === "hata" ? "alert" : "status");

      const ikon = document.createElement("span");
      ikon.className = "durum-ikon";
      ikon.setAttribute("aria-hidden", "true");
      ikon.textContent = tur === "hata" ? "!" : "i";
      kutu.appendChild(ikon);

      const metin = document.createElement("span");
      metin.className = "durum-metin";
      metin.textContent = mesaj;
      kutu.appendChild(metin);

      if (tekrarDene) {
        const buton = document.createElement("button");
        buton.type = "button";
        buton.className = "durum-buton";
        buton.textContent = "Tekrar dene";
        buton.addEventListener("click", () => {
          kapat(anahtar);
          tekrarDene();
        });
        kutu.appendChild(buton);
      }

      const kapatButon = document.createElement("button");
      kapatButon.type = "button";
      kapatButon.className = "durum-kapat";
      kapatButon.setAttribute("aria-label", "Bildirimi kapat");
      kapatButon.textContent = "×";
      kapatButon.addEventListener("click", () => kapat(anahtar));
      kutu.appendChild(kapatButon);

      serit.appendChild(kutu);
    });
    serit.hidden = bildirimler.size === 0;
  }

  function kapat(anahtar) {
    if (bildirimler.delete(anahtar)) seritCiz();
  }

  return {
    yuklemeBasla(anahtar, metin) {
      yuklenenler.set(anahtar, metin);
      gostergeCiz();
    },
    yuklemeBitti(anahtar) {
      yuklenenler.delete(anahtar);
      gostergeCiz();
    },
    hata(anahtar, mesaj, tekrarDene = null) {
      bildirimler.set(anahtar, { tur: "hata", mesaj, tekrarDene });
      seritCiz();
    },
    bilgi(anahtar, mesaj) {
      bildirimler.set(anahtar, { tur: "bilgi", mesaj, tekrarDene: null });
      seritCiz();
    },
    kapat,
    // Şerit içindeki tıklamaların "panel dışına tıklandı" sayılmaması için
    icerir(hedef) {
      elemanlariHazirla();
      return serit.contains(hedef) || gosterge.contains(hedef);
    }
  };
})();
