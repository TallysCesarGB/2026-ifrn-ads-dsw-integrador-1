// "Enviar no privado": manda uma indicação (post do feed ou título da página
// do filme) para uma conversa. Botões: [data-share-post="<id>"] ou
// [data-share-film="<media_type>:<tmdb_id>"], com data-share-title.
(function () {
  const dialog = document.getElementById("shareDialog");
  if (!dialog || typeof dialog.showModal !== "function") return;
  const subtitle = document.getElementById("shareDialogSubtitle");
  const message = document.getElementById("shareMessage");
  const search = document.getElementById("shareSearch");
  const results = document.getElementById("shareResults");
  const JSON_HEADERS = { "Content-Type": "application/json" };
  let target = null;
  let searchTimer = null;
  let requestSeq = 0;

  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return `${Date.now()}-${Math.random()}`.replace(/\./g, "");
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function open(btn) {
    if (btn.dataset.sharePost) {
      target = { post_id: Number(btn.dataset.sharePost) };
    } else {
      const [mediaType, tmdbId] = btn.dataset.shareFilm.split(":");
      target = { media_type: mediaType, tmdb_id: Number(tmdbId) };
    }
    target.key = btn.dataset.sharePost || btn.dataset.shareFilm;
    subtitle.textContent = `“${btn.dataset.shareTitle}”`;
    message.value = "";
    search.value = "";
    dialog.showModal();
    load("");
    search.focus();
  }

  async function load(query) {
    const seq = ++requestSeq;
    try {
      const people = await window.fetchJSON(
        `/api/v1/conversations/recipients/?q=${encodeURIComponent(query)}`
      );
      if (seq !== requestSeq) return;
      render(people);
    } catch (err) {
      if (seq === requestSeq) {
        results.replaceChildren(el("li", "share-empty", "Não foi possível carregar. Tente de novo."));
      }
    }
  }

  function render(people) {
    if (!people.length) {
      results.replaceChildren(
        el(
          "li",
          "share-empty",
          "Ninguém encontrado. Dá para enviar para suas conversas e para quem você segue, se a pessoa aceitar mensagens."
        )
      );
      return;
    }
    results.replaceChildren(
      ...people.map((person) => {
        const row = el("li", "share-row");
        const img = el("img", "avatar-sm");
        img.src = person.avatar_url;
        img.alt = "";
        img.width = 36;
        img.height = 36;
        const who = el("span", "share-who");
        who.appendChild(el("strong", "", person.display_name));
        who.appendChild(el("small", "", `@${person.username}`));
        const btn = el("button", "share-send", "Enviar");
        btn.type = "button";
        btn.dataset.username = person.username;
        row.append(img, who, btn);
        return row;
      })
    );
  }

  async function sendTo(btn) {
    const { username } = btn.dataset;
    // Mesmo client_id ao tentar de novo: o servidor não duplica a mensagem.
    btn.dataset.clientId = btn.dataset.clientId || uuid();
    btn.disabled = true;
    btn.textContent = "Enviando…";
    const row = btn.closest(".share-row");
    const oldError = row.querySelector(".share-error");
    if (oldError) oldError.remove();
    try {
      const conv = await window.fetchJSON("/api/v1/conversations/", {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify({ username }),
      });
      const body = { client_id: btn.dataset.clientId };
      if (target.post_id) body.post_id = target.post_id;
      else Object.assign(body, { media_type: target.media_type, tmdb_id: target.tmdb_id });
      const text = message.value.trim();
      if (text) body.content = text;
      await window.fetchJSON(`/api/v1/conversations/${conv.id}/messages/`, {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify(body),
      });
      btn.textContent = "Enviado";
      btn.classList.add("sent");
    } catch (err) {
      btn.disabled = false;
      btn.textContent = "Tentar de novo";
      const detail = (err && err.data && err.data.detail) || "Não foi possível enviar.";
      row.appendChild(el("span", "share-error", detail));
    }
  }

  document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-share-post], [data-share-film]");
    if (opener) {
      event.preventDefault();
      open(opener);
    }
  });
  results.addEventListener("click", (event) => {
    const btn = event.target.closest(".share-send");
    if (btn && !btn.classList.contains("sent")) sendTo(btn);
  });
  search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => load(search.value), 250);
  });
  document.getElementById("shareDialogClose").addEventListener("click", () => dialog.close());
  // Clique no fundo escurecido fecha.
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
})();
