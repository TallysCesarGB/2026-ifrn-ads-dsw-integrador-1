// static/js/profile.js
(function () {
  // ── Editar perfil (mostrar/ocultar formulário) ─────────
  const editBtn = document.getElementById("editProfileBtn");
  const cancelBtn = document.getElementById("cancelEditBtn");
  const editForm = document.getElementById("editProfileForm");
  const profileView = document.getElementById("profileView");

  if (editBtn) {
    editBtn.addEventListener("click", () => {
      editForm.style.display = "block";
      profileView.style.display = "none";
      editBtn.style.display = "none";
    });
  }
  if (cancelBtn) {
    cancelBtn.addEventListener("click", () => {
      editForm.style.display = "none";
      profileView.style.display = "block";
      editBtn.style.display = "inline-block";
    });
  }

  // ── Upload de avatar: clique no ícone abre o input de arquivo real ──
  const avatarEditBtn = document.getElementById("avatarEditBtn");
  const avatarFileInput = document.querySelector("#editProfileForm input[type=file]");
  if (avatarEditBtn && avatarFileInput) {
    avatarEditBtn.addEventListener("click", () => {
      editForm.style.display = "block";
      profileView.style.display = "none";
      if (editBtn) editBtn.style.display = "none";
      avatarFileInput.click();
    });
    avatarFileInput.addEventListener("change", () => {
      const file = avatarFileInput.files[0];
      if (!file) return;
      // Mesmo limite do servidor (#106): avisa antes de enviar.
      const maxBytes = parseInt(avatarFileInput.dataset.maxBytes, 10);
      if (maxBytes && file.size > maxBytes) {
        alert(`A foto pode ter no máximo ${Math.round(maxBytes / (1024 * 1024))} MB.`);
        avatarFileInput.value = "";
        return;
      }
      editForm.submit();
    });
  }

  // ── Grade de posts: "Ver mais" (#106) ─────────────────
  const loadMoreBtn = document.getElementById("loadMoreBtn");
  const grid = document.getElementById("profilePostGrid");
  if (loadMoreBtn && grid) {
    loadMoreBtn.addEventListener("click", async () => {
      const page = loadMoreBtn.dataset.nextPage;
      const params = new URLSearchParams({ page, tipo: loadMoreBtn.dataset.tipo });
      loadMoreBtn.disabled = true;
      loadMoreBtn.textContent = "Carregando…";
      try {
        const data = await window.fetchJSON(`${loadMoreBtn.dataset.url}?${params}`);
        grid.insertAdjacentHTML("beforeend", data.html);
        if (data.has_next) {
          loadMoreBtn.dataset.nextPage = parseInt(page, 10) + 1;
          loadMoreBtn.disabled = false;
          loadMoreBtn.textContent = "Ver mais";
        } else {
          loadMoreBtn.parentElement.remove();
        }
      } catch (e) {
        loadMoreBtn.disabled = false;
        loadMoreBtn.textContent = "Ver mais";
      }
    });
  }

  // ── Seguir / deixar de seguir ───────────────────────────
  const followBtn = document.getElementById("followBtn");
  if (followBtn) {
    followBtn.addEventListener("click", async () => {
      const userId = followBtn.dataset.userId;
      followBtn.disabled = true;
      try {
        const data = await window.fetchJSON(`/accounts/seguir/${userId}/`, { method: "POST" });
        followBtn.classList.toggle("following", data.following);
        followBtn.textContent = data.following ? "Deixar de seguir" : "+ Seguir";
        document.getElementById("followersCount").textContent = data.followers_count;
      } finally {
        followBtn.disabled = false;
      }
    });
  }
})();
