// Меню на телефоне
(() => {
  const b = document.querySelector(".burger"), n = document.getElementById("nav");
  if (b && n) b.addEventListener("click", () => { const o = n.classList.toggle("open"); b.setAttribute("aria-expanded", o); });
})();
// «Спросить CAIM»: вопрос уходит на /api/ask (Cloudflare Worker), ответ — только по данным сайта, со ссылками.
(() => {
  const f = document.getElementById("ask-form"), q = document.getElementById("ask-q"), out = document.getElementById("ask-a");
  if (!f) return;
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  f.addEventListener("submit", async e => {
    e.preventDefault();
    out.textContent = "…";
    try {
      const r = await fetch("/api/ask", {method: "POST", headers: {"content-type": "application/json"},
        body: JSON.stringify({q: q.value, lang: document.documentElement.lang, page: location.pathname})});
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      out.innerHTML = esc(d.answer) + (d.sources?.length ? "<p class='muted'>" +
        d.sources.map((s, i) => `[${i + 1}] <a href="${esc(s.url)}">${esc(s.title)}</a>`).join("<br>") + "</p>" : "");
    } catch (err) {
      out.textContent = document.documentElement.lang === "ru" ? "Сервис временно недоступен." : "Temporarily unavailable.";
    }
  });
})();
