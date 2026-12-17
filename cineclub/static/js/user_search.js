// static/js/user_search.js
// Busca de usuários na navbar, em todas as páginas. Usa GET /accounts/buscar/?q=
(function () {
  const input = document.getElementById("userSearchInput");
  const results = document.getElementById("userSearchResults");
  if (!input || !results) return;

  const MIN_LENGTH = 2;
  const DEBOUNCE_MS = 400;
  let debounceTimer = null;
  let lastQuery = "";

  // ── Celular: a lupa abre a busca por cima da navbar ──
  const box = document.getElementById("navSearch");
  const openBtn = document.getElementById("navSearchOpen");

  function toggleBox(open) {
    box.classList.toggle("open", open);
    openBtn.setAttribute("aria-expanded", String(open));
  }

  function clearResults() {
    clearTimeout(debounceTimer);
    lastQuery = ""; // descarta respostas que ainda estejam a caminho
    results.replaceChildren();
  }

  openBtn.addEventListener("click", () => {
    toggleBox(true);
    input.focus();
  });
  document.getElementById("navSearchClose").addEventListener("click", () => {
    input.value = "";
    clearResults();
    toggleBox(false);
    openBtn.focus();
  });
  // Clique fora ou Esc fecham os resultados; focar de novo refaz a busca.
  document.addEventListener("click", (e) => {
    if (box.contains(e.target) || openBtn.contains(e.target)) return;
    clearResults();
    toggleBox(false);
  });
  box.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    clearResults();
    if (box.classList.contains("open")) {
      toggleBox(false);
      openBtn.focus();
    }
  });
  input.addEventListener("focus", () => {
    if (!results.children.length) input.dispatchEvent(new Event("input"));
  });

  input.addEventListener("input", () => {
    clearTimeout(debounceTimer);
    const q = input.value.trim();
    lastQuery = q;
    if (q.length < MIN_LENGTH) {
      results.replaceChildren();
      return;
    }
    debounceTimer = setTimeout(() => search(q), DEBOUNCE_MS);
  });

  async function search(q) {
    try {
      const users = await window.fetchJSON(`/accounts/buscar/?q=${encodeURIComponent(q)}`);
      // Ignora respostas atrasadas de uma busca que já não é a atual.
      if (q === lastQuery) render(users);
    } catch (e) {
      if (q === lastQuery) showMessage("Não foi possível buscar agora. Tente novamente.");
      console.error(e);
    }
  }

  // Monta o HTML com DOM (textContent/setAttribute) em vez de concatenar
  // strings: nome, username e avatar vêm do usuário e não podem virar HTML.
  function render(users) {
    if (!users.length) {
      showMessage("Nenhum usuário encontrado.");
      return;
    }
    results.replaceChildren(...users.map(userItem));
  }

  function userItem(u) {
    const link = el("a", "user-search-item");
    link.href = `/accounts/perfil/${encodeURIComponent(u.username)}/`;

    const avatar = el("img");
    avatar.src = u.avatar_url;
    avatar.alt = "";

    const names = el("div", "user-search-names");
    names.append(el("div", "user-search-name", u.display_name), el("div", "user-search-username", `@${u.username}`));

    const stats = el("div", "user-search-stats");
    stats.append(el("div", null, `${u.posts_count} posts`), el("div", null, `${u.followers_count} seguidores`));

    link.append(avatar, names, stats);
    return link;
  }

  function showMessage(text) {
    results.replaceChildren(el("div", "user-search-empty", text));
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
})();
