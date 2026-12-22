// Tela de mensagens: envio pela API REST, atualizações pelo WebSocket
// (realtime.js). A mensagem aparece na hora (otimista) com um client_id; se a
// rede falhar, "Tentar de novo" reenvia o mesmo client_id e o servidor não
// duplica.
(function () {
  const shell = document.getElementById("chatShell");
  if (!shell) return;
  const RT = window.CineclubRealtime;
  const ME = Number(document.querySelector('meta[name="current-user"]').content);
  const list = document.getElementById("conversationList");
  const messagesEl = document.getElementById("chatMessages");
  const composer = document.getElementById("chatComposer");
  const input = document.getElementById("chatInput");
  const errorEl = document.getElementById("chatError");
  const typingEl = document.getElementById("chatTyping");
  const seenEl = document.getElementById("chatSeen");
  const otherUsername = shell.dataset.otherUsername;
  const TYPING_SEND_MS = 2500;
  const TYPING_SHOW_MS = 4000;
  const JSON_HEADERS = { "Content-Type": "application/json" };

  let conversationId = Number(shell.dataset.conversationId) || null;
  let otherLastRead = Number(shell.dataset.otherLastRead) || 0;
  let lastTypingSent = 0;
  let typingTimer = null;
  let readTimer = null;
  if (RT) RT.activeConversation = conversationId;

  const apiUrl = (path = "") => `/api/v1/conversations/${conversationId}/${path}`;

  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
      (c ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (c / 4)))).toString(16)
    );
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function formatTime(iso) {
    const d = new Date(iso);
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function preview(m) {
    if (m.is_removed) return "Mensagem apagada";
    if (m.film && !m.content) return `Indicou “${m.film.title}”`;
    if (m.film) return `“${m.film.title}”: ${m.content.slice(0, 80)}`;
    return m.content.slice(0, 100);
  }

  // ------------------------------------------------------------ mensagens

  function renderMessage(m) {
    const mine = m.sender.id === ME;
    const wrap = el("div", `chat-msg${mine ? " mine" : ""}${m.is_removed ? " removed" : ""}`);
    if (m.id) wrap.dataset.messageId = m.id;
    wrap.dataset.senderId = m.sender.id;
    if (m.client_id) wrap.dataset.clientId = m.client_id;
    const bubble = el("div", "chat-bubble");
    if (m.is_removed) {
      bubble.appendChild(el("em", "chat-removed", "Mensagem apagada"));
    } else {
      if (m.film) {
        const card = el("a", "chat-film");
        card.href = m.post_url || m.film.url;
        if (m.film.poster_url) {
          const img = el("img");
          img.src = m.film.poster_url;
          img.alt = "";
          img.width = 46;
          img.height = 69;
          img.loading = "lazy";
          card.appendChild(img);
        } else {
          const empty = el("span", "chat-film-empty");
          empty.innerHTML = window.icon("clapperboard");
          card.appendChild(empty);
        }
        const info = el("span", "chat-film-info");
        const kind =
          m.kind === "post"
            ? "Indicação compartilhada"
            : `Indicou ${m.film.media_type === "tv" ? "uma série" : "um filme"}`;
        info.appendChild(el("span", "chat-film-kind", kind));
        info.appendChild(el("strong", "", m.film.title));
        card.appendChild(info);
        bubble.appendChild(card);
      }
      if (m.content) bubble.appendChild(el("p", "chat-text", m.content));
    }
    wrap.appendChild(bubble);
    const meta = el("div", "chat-meta");
    const time = el("time", "", m.created_at ? formatTime(m.created_at) : "Enviando…");
    if (m.created_at) time.dateTime = m.created_at;
    meta.appendChild(time);
    if (mine && m.id && !m.is_removed) {
      const del = el("button", "chat-msg-delete");
      del.type = "button";
      del.setAttribute("aria-label", "Apagar mensagem");
      del.innerHTML = window.icon("trash-2", "icon-sm");
      meta.appendChild(del);
    }
    wrap.appendChild(meta);
    return wrap;
  }

  function messageNodes() {
    return Array.from(messagesEl.querySelectorAll(".chat-msg[data-message-id]"));
  }

  function lastId() {
    const nodes = messageNodes();
    return nodes.length ? Number(nodes[nodes.length - 1].dataset.messageId) : 0;
  }

  function firstId() {
    const nodes = messageNodes();
    return nodes.length ? Number(nodes[0].dataset.messageId) : 0;
  }

  function nearBottom() {
    return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < 120;
  }

  function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function insertMessage(m) {
    if (!messagesEl) return;
    const stick = nearBottom() || m.sender.id === ME;
    const node = renderMessage(m);
    const existing =
      messagesEl.querySelector(`.chat-msg[data-message-id="${m.id}"]`) ||
      (m.client_id && messagesEl.querySelector(`.chat-msg[data-client-id="${m.client_id}"]`));
    const empty = document.getElementById("chatEmpty");
    if (empty) empty.remove();
    if (existing) {
      existing.replaceWith(node);
    } else {
      const after = messageNodes().find((n) => Number(n.dataset.messageId) > m.id);
      if (after) messagesEl.insertBefore(node, after);
      else messagesEl.appendChild(node);
    }
    if (stick) scrollToBottom();
    updateSeen();
  }

  function updateSeen() {
    if (!seenEl || !messagesEl) return;
    const nodes = messageNodes();
    const last = nodes[nodes.length - 1];
    const show =
      last && Number(last.dataset.senderId) === ME && Number(last.dataset.messageId) <= otherLastRead;
    seenEl.classList.toggle("is-hidden", !show);
  }

  function showError(text) {
    if (!errorEl) return;
    errorEl.textContent = text || "";
    errorEl.classList.toggle("is-hidden", !text);
  }

  function errorText(err) {
    if (err && err.data) {
      if (err.data.detail) return err.data.detail;
      const first = Object.values(err.data)[0];
      if (Array.isArray(first)) return first[0];
    }
    if (err && err.status === 429) return "Muitas mensagens seguidas. Espere um pouco.";
    return "Não foi possível enviar. Verifique sua conexão.";
  }

  // ------------------------------------------------------------ envio

  async function ensureConversation() {
    if (conversationId) return;
    const conv = await window.fetchJSON("/api/v1/conversations/", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ username: otherUsername }),
    });
    conversationId = conv.id;
    shell.dataset.conversationId = conv.id;
    if (RT) RT.activeConversation = conv.id;
    history.replaceState(null, "", `/mensagens/${conv.id}/`);
  }

  async function sendText(content, clientId, pendingNode) {
    showError("");
    try {
      await ensureConversation();
      const message = await window.fetchJSON(apiUrl("messages/"), {
        method: "POST",
        headers: JSON_HEADERS,
        body: JSON.stringify({ content, client_id: clientId }),
      });
      insertMessage(message);
      upsertConversation(conversationId, message);
    } catch (err) {
      pendingNode.classList.add("failed");
      const time = pendingNode.querySelector("time");
      time.textContent = "Não enviada";
      const retry = el("button", "chat-retry", "Tentar de novo");
      retry.type = "button";
      retry.addEventListener("click", () => {
        retry.remove();
        pendingNode.classList.remove("failed");
        time.textContent = "Enviando…";
        sendText(content, clientId, pendingNode);
      });
      pendingNode.querySelector(".chat-meta").appendChild(retry);
      showError(errorText(err));
    }
  }

  function autoresize() {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  }

  if (composer) {
    composer.addEventListener("submit", (event) => {
      event.preventDefault();
      const content = input.value.trim();
      if (!content) return;
      const clientId = uuid();
      const pending = renderMessage({
        sender: { id: ME },
        content,
        client_id: clientId,
        kind: "text",
      });
      pending.classList.add("pending");
      const empty = document.getElementById("chatEmpty");
      if (empty) empty.remove();
      messagesEl.appendChild(pending);
      scrollToBottom();
      input.value = "";
      autoresize();
      sendText(content, clientId, pending);
    });
    input.addEventListener("keydown", (event) => {
      // Enter envia; Shift+Enter quebra a linha (e não envia no meio de uma
      // composição de acentos/IME).
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
        event.preventDefault();
        composer.requestSubmit();
      }
    });
    input.addEventListener("input", () => {
      autoresize();
      const now = Date.now();
      if (RT && conversationId && now - lastTypingSent > TYPING_SEND_MS) {
        lastTypingSent = now;
        RT.send({ type: "typing", conversation: conversationId });
      }
    });
    input.focus();
  }

  // ------------------------------------------------------------ leitura

  function markRead() {
    clearTimeout(readTimer);
    readTimer = setTimeout(() => {
      if (!conversationId || document.visibilityState !== "visible") return;
      const id = lastId();
      if (!id) return;
      window
        .fetchJSON(apiUrl("read/"), {
          method: "POST",
          headers: JSON_HEADERS,
          body: JSON.stringify({ message_id: id }),
        })
        .catch(() => {});
    }, 300);
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") markRead();
  });

  // ------------------------------------------------------------ histórico

  const olderBtn = document.getElementById("chatLoadOlder");
  if (olderBtn) {
    olderBtn.addEventListener("click", async () => {
      olderBtn.disabled = true;
      const previousHeight = messagesEl.scrollHeight;
      try {
        const data = await window.fetchJSON(apiUrl(`messages/?before=${firstId()}`));
        const first = messageNodes()[0];
        data.results.forEach((m) => messagesEl.insertBefore(renderMessage(m), first));
        messagesEl.scrollTop += messagesEl.scrollHeight - previousHeight;
        if (data.has_more) olderBtn.disabled = false;
        else olderBtn.remove();
      } catch (err) {
        olderBtn.disabled = false;
      }
    });
  }

  if (messagesEl) {
    messagesEl.addEventListener("click", async (event) => {
      const btn = event.target.closest(".chat-msg-delete");
      if (!btn) return;
      const node = btn.closest(".chat-msg");
      if (!confirm("Apagar esta mensagem para todos?")) return;
      try {
        await window.fetchJSON(apiUrl(`messages/${node.dataset.messageId}/`), { method: "DELETE" });
        markRemoved(Number(node.dataset.messageId));
      } catch (err) {
        showError(errorText(err));
      }
    });
  }

  function markRemoved(messageId) {
    const node = messagesEl && messagesEl.querySelector(`.chat-msg[data-message-id="${messageId}"]`);
    if (!node) return;
    node.replaceWith(
      renderMessage({
        id: messageId,
        sender: { id: Number(node.dataset.senderId) },
        is_removed: true,
        created_at: node.querySelector("time").dateTime,
      })
    );
  }

  async function catchUp() {
    if (!conversationId || !messagesEl) return;
    try {
      const data = await window.fetchJSON(apiUrl(`messages/?after=${lastId()}`));
      data.results.forEach(insertMessage);
      if (data.results.length) markRead();
    } catch (err) {
      console.error(err);
    }
  }

  // ------------------------------------------------------------ caixa de entrada

  function listItem(convId) {
    return list && list.querySelector(`.chat-list-item[data-conversation-id="${convId}"]`);
  }

  function setUnread(item, count) {
    const badge = item.querySelector(".chat-unread");
    badge.textContent = count;
    badge.classList.toggle("is-hidden", !count);
    item.classList.toggle("unread", Boolean(count));
  }

  function buildListItem(conv) {
    const item = el("li", "chat-list-item");
    item.dataset.conversationId = conv.id;
    const link = el("a");
    link.href = `/mensagens/${conv.id}/`;
    const img = el("img", "avatar-sm");
    img.src = conv.other.avatar_url;
    img.alt = "";
    img.width = 44;
    img.height = 44;
    const body = el("span", "chat-list-body");
    body.appendChild(el("span", "chat-list-name", conv.other.display_name));
    body.appendChild(el("span", "chat-list-preview"));
    const side = el("span", "chat-list-side");
    side.appendChild(el("time"));
    side.appendChild(el("span", "nav-badge chat-unread is-hidden"));
    link.append(img, body, side);
    item.appendChild(link);
    return item;
  }

  async function refreshList() {
    if (!list) return;
    try {
      const data = await window.fetchJSON("/api/v1/conversations/?limit=50");
      list.innerHTML = "";
      data.results.forEach((conv) => {
        const item = buildListItem(conv);
        if (conv.last_message) {
          const prefix = conv.last_message.sender_id === ME ? "Você: " : "";
          item.querySelector(".chat-list-preview").textContent = prefix + conv.last_message.preview;
          item.querySelector("time").textContent = formatTime(conv.last_message.created_at).split(" ")[0];
        }
        if (conv.id === conversationId) item.classList.add("active");
        setUnread(item, conv.id === conversationId ? 0 : conv.unread);
        list.appendChild(item);
      });
    } catch (err) {
      console.error(err);
    }
  }

  function upsertConversation(convId, message) {
    if (!list) return;
    const item = listItem(convId);
    if (!item) {
      refreshList();
      return;
    }
    const prefix = message.sender.id === ME ? "Você: " : "";
    item.querySelector(".chat-list-preview").textContent = prefix + preview(message);
    item.querySelector("time").textContent = formatTime(message.created_at).split(" ")[0];
    if (convId !== conversationId && message.sender.id !== ME) {
      const badge = item.querySelector(".chat-unread");
      setUnread(item, (Number(badge.textContent) || 0) + 1);
    }
    list.prepend(item);
    const empty = document.getElementById("conversationListEmpty");
    if (empty) empty.remove();
  }

  // ------------------------------------------------------------ eventos ao vivo

  function hideTyping() {
    if (typingEl) typingEl.classList.add("is-hidden");
  }

  if (RT) {
    RT.subscribe((data) => {
      const active = conversationId && data.conversation === conversationId;
      switch (data.type) {
        case "message":
          if (active) {
            insertMessage(data.message);
            if (data.message.sender.id !== ME) {
              hideTyping();
              markRead();
            }
          }
          if (!listItem(data.conversation) || data.message.sender.id !== ME || !active) {
            upsertConversation(data.conversation, data.message);
          }
          break;
        case "message.removed":
          if (active) markRemoved(data.message_id);
          break;
        case "read_receipt":
          if (active) {
            otherLastRead = Math.max(otherLastRead, data.message_id);
            updateSeen();
          }
          break;
        case "typing":
          if (active && data.user === otherUsername && typingEl) {
            typingEl.classList.remove("is-hidden");
            clearTimeout(typingTimer);
            typingTimer = setTimeout(hideTyping, TYPING_SHOW_MS);
          }
          break;
        case "conversation.read": {
          const item = listItem(data.conversation);
          if (item) setUnread(item, 0);
          break;
        }
        case "conversation.hidden": {
          const item = listItem(data.conversation);
          if (item) item.remove();
          if (active) window.location.href = "/mensagens/";
          break;
        }
        case "reconnected":
          catchUp();
          refreshList();
          break;
        default:
          break;
      }
    });
  }

  if (messagesEl) {
    scrollToBottom();
    updateSeen();
  }
})();
