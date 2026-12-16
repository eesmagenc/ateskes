// AteşKes — Ortak yardımcılar (diğer tüm betiklerden önce yüklenir)

// Backend'den gelen metinler (OSM isimleri, açıklamalar vb.) HTML'e
// basılmadan önce kaçırılır.
function htmlKacis(metin) {
  return String(metin ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}
