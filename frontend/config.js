// AteşKes — Backend adresi (frontend'in tek ayar dosyası)
//
// Yerelde (localhost / 127.0.0.1 / dosyadan açınca) YEREL adres kullanılır.
// Canlıda (Netlify vb.) CANLI adres kullanılır. Esma backend'i Render/Railway'e
// deploy edince adresini aşağıya yazın, örn. "https://ateskes-api.onrender.com".
// Not: Site HTTPS ise backend de HTTPS olmalı; tarayıcı HTTP isteği engeller.
// CANLI adres boşken canlı site backend'e ulaşamaz ve "Örnek veri" gösterir.
const YEREL_BACKEND_URL = "http://localhost:8000";
const CANLI_BACKEND_URL = "";

const BACKEND_URL = (() => {
  const yerelMi = ["localhost", "127.0.0.1", ""].includes(location.hostname);
  return (!yerelMi && CANLI_BACKEND_URL) || YEREL_BACKEND_URL;
})();
