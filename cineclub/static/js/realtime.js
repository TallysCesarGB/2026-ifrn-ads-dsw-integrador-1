// Tempo real (chat e notificações): uma conexão WebSocket por aba.
//
// O servidor só *entrega* eventos por aqui; tudo o que importa é gravado pela
// API REST. Se a conexão cair, reconecta com espera exponencial e aleatória
// (para milhares de abas não voltarem todas no mesmo segundo) e avisa as
// telas com {type: "reconnected"}, para buscarem pela API o que perderam.
(function () {
  const wsMeta = document.querySelector('meta[name="ws-url"]');
  const userMeta = document.querySelector('meta[name="current-user"]');
  if (!wsMeta || !userMeta || !("WebSocket" in window)) return;

  const USER_ID = Number(userMeta.content);
  const URL_WS =
    wsMeta.content || `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/`;
  const CLOSE_UNAUTHENTICATED = 4401;
  const HEARTBEAT_MS = 25000;
  const MAX_DELAY_MS = 30000;
  const TOAST_MS = 5000;
  const BASE_TITLE = document.title;

  const listeners = new Set();
  const unread = { notifications: 0, messages: 0 };
  let socket = null;
  let attempts = 0;
  let everConnected = false;
  let heartbeat = null;
  let reconnectTimer = null;

  document.querySelectorAll("[data-unread-badge]").forEach((badge) => {
    unread[badge.dataset.unreadBadge] = Number(badge.textContent) || 0;
  });

  function emit(payload) {
    listeners.forEach((fn) => {
      try {
        fn(payload);
      } catch (err) {
        console.error(err);
      }
    });
  }

  function setBadge(kind, count) {
    unread[kind] = count;
    document.querySelectorAll(`[data-unread-badge="${kind}"]`).forEach((badge) => {
      badge.textContent = count > 99 ? "99+" : String(count);
      badge.classList.toggle("is-hidden", !count);
    });
    const total = unread.notifications + unread.messages;
    document.title = total ? `(${total}) ${BASE_TITLE}` : BASE_TITLE;
  }

  function applyUnread(counts) {
    if (!counts) return;
    Object.entries(counts).forEach(([kind, count]) => setBadge(kind, count));
  }

  function toast(text, href) {
    const stack = document.getElementById("toastStack");
    if (!stack) return;
    const tag = href ? "a" : "div";
    const item = document.createElement(tag);
    item.className = "toast";
    if (href) item.href = href;
    item.textContent = text;
    stack.appendChild(item);
    setTimeout(() => {
      item.classList.add("toast-hide");
      setTimeout(() => item.remove(), 300);
    }, TOAST_MS);
  }

  function notificationText(n) {
    const title = n.post_title ? ` “${n.post_title}”` : "";
    return `@${n.actor.username} ${n.text}${title}`;
  }

  function messagePreview(m) {
    if (m.film && !m.content) return `indicou “${m.film.title}”`;
    return m.content.length > 60 ? `${m.content.slice(0, 60)}…` : m.content;
  }

  function onMessage(event) {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch (err) {
      return;
    }
    applyUnread(data.unread);
    if (data.type === "notification") {
      toast(notificationText(data.notification), data.notification.url);
    } else if (
      data.type === "message" &&
      data.message.sender.id !== USER_ID &&
      api.activeConversation !== data.conversation
    ) {
      toast(`@${data.message.sender.username}: ${messagePreview(data.message)}`, `/mensagens/${data.conversation}/`);
    }
    emit(data);
  }

  function send(payload) {
    if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(payload));
  }

  function scheduleReconnect() {
    const base = Math.min(MAX_DELAY_MS, 1000 * 2 ** attempts);
    attempts += 1;
    reconnectTimer = setTimeout(connect, base * (0.5 + Math.random() / 2));
  }

  function connect() {
    clearTimeout(reconnectTimer);
    socket = new WebSocket(URL_WS);
    socket.addEventListener("open", () => {
      const reconnected = everConnected;
      everConnected = true;
      attempts = 0;
      heartbeat = setInterval(() => send({ type: "ping" }), HEARTBEAT_MS);
      if (reconnected) emit({ type: "reconnected" });
    });
    socket.addEventListener("message", onMessage);
    socket.addEventListener("close", (event) => {
      clearInterval(heartbeat);
      socket = null;
      // Sessão expirou: reconectar não adianta até um novo login.
      if (event.code !== CLOSE_UNAUTHENTICATED) scheduleReconnect();
    });
  }

  function reconnectNow() {
    if (socket) return;
    attempts = 0;
    connect();
  }
  window.addEventListener("online", reconnectNow);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") reconnectNow();
  });

  const api = {
    userId: USER_ID,
    activeConversation: null,
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    send,
    toast,
    setBadge,
  };
  window.CineclubRealtime = api;
  setBadge("notifications", unread.notifications);
  connect();
})();
