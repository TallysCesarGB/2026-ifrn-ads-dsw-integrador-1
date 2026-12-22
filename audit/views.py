import logging

from django.http import HttpResponseServerError
from django.template.loader import render_to_string
from django.views.decorators.csrf import requires_csrf_token

from .context import get_request_id

logger = logging.getLogger(__name__)


@requires_csrf_token
def server_error(request, template_name="500.html"):
    """Página de erro com o código da requisição: a pessoa informa o código e
    ele leva direto à linha do log. Sem `request` no contexto, como a view
    padrão do Django: consultar o usuário poderia falhar de novo."""
    request_id = get_request_id()
    try:
        html: str = render_to_string(template_name, {"request_id": request_id})
    except Exception:
        # O template usa os estáticos; se o erro vier de lá, sobra o texto.
        logger.exception("A página de erro também falhou")
        html = f"Erro no servidor. Código: {request_id}"
    return HttpResponseServerError(html)
