// Funções globais do site (CSRF, ícones, fetchJSON, mensagens e confirmações).
// Era um <script> inline no base.html; saiu para a CSP não precisar de
// 'unsafe-inline' (#153).
// Token CSRF renderizado pelo Django na <meta name="csrf-token">.
window.CSRF_TOKEN = document.querySelector('meta[name="csrf-token"]').content;
// Ícones do sprite Lucide: mesmo HTML que a template tag icon gera (#54).
window.ICON_SPRITE = document.querySelector('meta[name="icon-sprite"]').content;
window.icon = function(name, extraClass) {
  const cls = extraClass ? `icon ${extraClass}` : 'icon';
  return `<svg class="${cls}" aria-hidden="true" focusable="false"><use href="${window.ICON_SPRITE}#${name}"></use></svg>`;
};
window.setIcon = function(svg, name) {
  svg.querySelector('use').setAttribute('href', `${window.ICON_SPRITE}#${name}`);
};
window.fetchJSON = async function(url, options = {}) {
  options.headers = Object.assign({
      'X-CSRFToken': window.CSRF_TOKEN
    },
    options.headers || {}
  );
  const res = await fetch(url, options);
  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : null;
  if (!res.ok) throw {
    status: res.status,
    data
  };
  return data;
};
// Mensagens do Django (messages framework): fechar no X e sumir sozinhas.
(function() {
  const AUTO_DISMISS_MS = 4000;
  document.querySelectorAll('.messages .alert').forEach(function(el) {
    const dismiss = function() {
      el.classList.add('alert-hide');
      // Remove após o fade (ou já, se a transição estiver desligada).
      setTimeout(function() {
        el.remove();
      }, 300);
    };
    el.querySelector('.alert-close').addEventListener('click', dismiss);
    if (el.hasAttribute('data-autodismiss')) setTimeout(dismiss, AUTO_DISMISS_MS);
  });
})();
// <form data-confirm="Pergunta?">: pede confirmação antes de enviar. Substitui
// os onsubmit="return confirm(...)" inline (#153).
document.addEventListener('submit', function(event) {
  const message = event.target.dataset && event.target.dataset.confirm;
  if (message && !window.confirm(message)) event.preventDefault();
});
