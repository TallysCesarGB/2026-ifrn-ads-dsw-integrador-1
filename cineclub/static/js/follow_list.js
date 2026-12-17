// static/js/follow_list.js
// Popup de seguidores/seguindo no perfil. Usa GET /accounts/perfil/<username>/seguidores|seguindo/
(function () {
  const dialog = document.getElementById("followListDialog");
  if (!dialog) return;

  const title = document.getElementById("followListTitle");
  const items = document.getElementById("followListItems");
  const more = document.getElementById("followListMore");
  const moreBtn = more.querySelector("button");
  let current = null; // lista aberta: { url, empty, page }

  document.querySelectorAll("[data-follow-list]").forEach((btn) => {
    btn.addEventListener("click", () => {
      current = { url: btn.dataset.followList, empty: btn.dataset.empty, page: 1 };
      title.textContent = btn.dataset.title;
      items.replaceChildren(message("Carregando…"));
      more.hidden = true;
      dialog.showModal();
      load(current);
    });
  });

  moreBtn.addEventListener("click", () => load(current));
  document.getElementById("followListClose").addEventListener("click", () => dialog.close());
  // Clique no fundo escurecido: o alvo é o próprio <dialog>, não o conteúdo.
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });

  async function load(list) {
    moreBtn.disabled = true;
    try {
      const data = await window.fetchJSON(`${list.url}?page=${list.page}`);
      if (list !== current) return; // outra lista foi aberta nesse meio-tempo
      if (list.page === 1) items.replaceChildren();
      items.append(...data.users.map(userItem));
      if (!items.children.length) items.append(message(list.empty));
      list.page += 1;
      more.hidden = !data.has_next;
    } catch (e) {
      console.error(e);
      if (list !== current) return;
      // Na primeira página troca o "Carregando…"; nas outras mantém a lista e o botão.
      if (list.page === 1) items.replaceChildren(message("Não foi possível carregar agora."));
    } finally {
      moreBtn.disabled = false;
    }
  }

  // DOM em vez de HTML concatenado: nome e avatar vêm do usuário.
  function userItem(u) {
    const link = el("a", "user-search-item");
    link.href = `/accounts/perfil/${encodeURIComponent(u.username)}/`;
    const avatar = el("img");
    avatar.src = u.avatar_url;
    avatar.alt = "";
    const names = el("div", "user-search-names");
    names.append(
      el("div", "user-search-name", u.display_name),
      el("div", "user-search-username", `@${u.username}`)
    );
    link.append(avatar, names);
    return link;
  }

  function message(text) {
    return el("div", "user-search-empty", text);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
})();
