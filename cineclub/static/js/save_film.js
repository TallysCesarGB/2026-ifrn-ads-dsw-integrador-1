// static/js/save_film.js
// Botão de salvar para assistir (feed e página do filme).
(function () {
  // Delegado no document: vale também para os posts que o "Ver mais" acrescenta.
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-save-url]");
    if (!btn) return;
    btn.disabled = true;
    try {
      const data = await window.fetchJSON(btn.dataset.saveUrl, { method: "POST" });
      // O mesmo filme pode aparecer em vários posts do feed.
      document.querySelectorAll(`[data-save-url="${btn.dataset.saveUrl}"]`).forEach((other) => {
        other.classList.toggle("saved", data.saved);
        other.setAttribute("aria-pressed", String(data.saved));
      });
    } catch (err) {
      console.error(err);
      alert("Não foi possível salvar agora. Tente novamente.");
    } finally {
      btn.disabled = false;
    }
  });
})();
