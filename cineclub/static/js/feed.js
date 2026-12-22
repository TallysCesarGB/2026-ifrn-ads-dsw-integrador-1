// static/js/feed.js
// Interações do feed: curtir, comentar, recomendar, paginação "ver mais".
(function () {
  const container = document.getElementById("postsContainer");
  if (!container) return;

  function bindPost(card) {
    // "Ver mais" chama bindAll de novo: não duplica os listeners dos cards já ligados.
    if (card.dataset.bound) return;
    card.dataset.bound = "1";
    const postId = card.dataset.postId;

    const deleteForm = card.querySelector(".delete-post-form");
    if (deleteForm) {
      deleteForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (!confirm("Excluir esta indicação? Essa ação não pode ser desfeita.")) return;
        try {
          await window.fetchJSON(deleteForm.action, {
            method: "POST",
            headers: { Accept: "application/json" },
          });
          card.remove();
        } catch (err) {
          console.error(err);
          alert("Não foi possível excluir a indicação.");
        }
      });
    }

    const likeBtn = card.querySelector(".like-btn");
    async function toggleLike() {
      try {
        const data = await window.fetchJSON(`/posts/${postId}/curtir/`, { method: "POST" });
        // O CSS preenche o coração quando o botão tem .liked
        likeBtn.classList.toggle("liked", data.liked);
        likeBtn.setAttribute("aria-pressed", String(data.liked));
        likeBtn.querySelector(".like-count").textContent = data.likes_count || "";
      } catch (e) {
        console.error(e);
      }
    }
    if (likeBtn) likeBtn.addEventListener("click", toggleLike);

    // Pôster: um clique abre o filme; dois cliques curtem (e nunca descurtem,
    // como nas redes sociais). O clique simples espera um instante para saber
    // se vem o segundo. Teclado (Enter) e Ctrl/Cmd/meio-clique seguem o link
    // na hora, do jeito normal.
    const poster = card.querySelector(".post-poster-wrap");
    const burst = card.querySelector(".post-like-burst");
    const DOUBLE_CLICK_MS = 280;
    let pendingOpen = null;
    if (poster && likeBtn) {
      poster.addEventListener("click", (e) => {
        if (e.detail === 0 || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        if (pendingOpen) {
          clearTimeout(pendingOpen);
          pendingOpen = null;
          if (burst) {
            burst.classList.remove("is-on");
            void burst.offsetWidth; // reinicia a animação em curtidas seguidas
            burst.classList.add("is-on");
          }
          if (!likeBtn.classList.contains("liked")) toggleLike();
          return;
        }
        pendingOpen = setTimeout(() => {
          pendingOpen = null;
          window.location.assign(poster.href);
        }, DOUBLE_CLICK_MS);
      });
    }

    const recommendBtn = card.querySelector(".recommend-btn");
    if (recommendBtn) {
      recommendBtn.addEventListener("click", async () => {
        recommendBtn.disabled = true;
        try {
          const data = await window.fetchJSON(`/posts/${postId}/recomendar/`, { method: "POST" });
          // Toggle (#45): o próprio botão mostra o estado, sem alert().
          recommendBtn.classList.toggle("recommended", data.recommended);
          recommendBtn.setAttribute("aria-pressed", String(data.recommended));
          recommendBtn.querySelector(".recommend-label").textContent = data.recommended
            ? "Recomendado"
            : "Recomendar";
          recommendBtn.querySelector(".recommend-count").textContent =
            data.recommendations_count || "";
        } catch (e) {
          console.error(e);
        } finally {
          recommendBtn.disabled = false;
        }
      });
    }

    const commentToggle = card.querySelector(".comment-toggle-btn");
    const commentsBox = card.querySelector(`#comments-${postId}`);
    if (commentToggle && commentsBox) {
      commentToggle.addEventListener("click", async () => {
        const isOpen = commentsBox.classList.contains("open");
        if (isOpen) {
          commentsBox.classList.remove("open");
          return;
        }
        commentsBox.classList.add("open");
        try {
          const comments = await window.fetchJSON(`/posts/${postId}/comentarios/`);
          const list = commentsBox.querySelector(".comments-list");
          list.innerHTML = comments
            .map(
              (c) => `
              <div class="comment-item" data-comment-id="${c.id}">
                <span class="who">@${escapeHtml(c.username)}</span> ${escapeHtml(c.content)}
                ${c.movie_rating ? `<span class="comment-rating">${window.icon("star", "icon-sm rating-star")} ${Number(c.movie_rating).toFixed(1)}</span>` : ""}
                ${deleteCommentButton(c)}
              </div>`
            )
            .join("");
        } catch (e) {
          console.error(e);
        }
      });
    }

    if (commentsBox) {
      commentsBox.addEventListener("click", async (e) => {
        const btn = e.target.closest(".comment-delete-btn");
        if (!btn) return;
        const item = btn.closest(".comment-item");
        if (!confirm("Excluir este comentário?")) return;
        try {
          const data = await window.fetchJSON(`/comentarios/${item.dataset.commentId}/excluir/`, {
            method: "POST",
          });
          item.remove();
          card.querySelector(".comment-count").textContent = data.comments_count || "";
        } catch (err) {
          console.error(err);
          alert("Não foi possível excluir o comentário.");
        }
      });
    }

    const commentForm = card.querySelector(".comment-form");
    if (commentForm) {
      commentForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const input = commentForm.querySelector("input[name=content]");
        const content = input.value.trim();
        if (!content) return;
        try {
          const comment = await window.fetchJSON(`/posts/${postId}/comentarios/novo/`, {
            method: "POST",
            headers: { "Content-Type": "application/x-www-form-urlencoded" },
            body: `content=${encodeURIComponent(content)}`,
          });
          const list = commentsBox.querySelector(".comments-list");
          list.insertAdjacentHTML(
            "beforeend",
            `<div class="comment-item" data-comment-id="${comment.id}"><span class="who">@${escapeHtml(comment.username)}</span> ${escapeHtml(comment.content)}${deleteCommentButton(comment)}</div>`
          );
          input.value = "";
          const countEl = card.querySelector(".comment-count");
          countEl.textContent = (parseInt(countEl.textContent || "0", 10) || 0) + 1;
        } catch (e) {
          console.error(e);
        }
      });
    }
  }

  function deleteCommentButton(c) {
    if (!c.can_delete) return "";
    return `<button type="button" class="comment-delete-btn" aria-label="Excluir comentário">${window.icon("trash-2", "icon-sm")}</button>`;
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function bindAll() {
    container.querySelectorAll(".post-card").forEach(bindPost);
  }

  bindAll();

  const loadMoreBtn = document.getElementById("loadMoreBtn");
  if (loadMoreBtn) {
    loadMoreBtn.addEventListener("click", async () => {
      const page = loadMoreBtn.dataset.nextPage;
      loadMoreBtn.disabled = true;
      loadMoreBtn.textContent = "Carregando…";
      try {
        const data = await window.fetchJSON(`/feed/mais/?page=${page}`);
        container.insertAdjacentHTML("beforeend", data.html);
        bindAll();
        if (data.has_next) {
          loadMoreBtn.dataset.nextPage = parseInt(page, 10) + 1;
          loadMoreBtn.disabled = false;
          loadMoreBtn.textContent = "Ver mais";
        } else {
          loadMoreBtn.remove();
        }
      } catch (e) {
        loadMoreBtn.disabled = false;
        loadMoreBtn.textContent = "Ver mais";
      }
    });
  }
  // Página da indicação vinda de uma notificação de comentário: já abre os
  // comentários.
  const openComments = container && container.dataset.openComments;
  if (openComments) {
    const toggle = container.querySelector(`.post-card[data-post-id="${openComments}"] .comment-toggle-btn`);
    if (toggle) toggle.click();
  }
})();
