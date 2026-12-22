from django.http import HttpResponseServerError
from django.template.loader import render_to_string
from django.views.decorators.csrf import requires_csrf_token

from .context import get_request_id


@requires_csrf_token
def server_error(request, template_name="500.html"):
    """Página de erro com o código da requisição: a pessoa informa o código e
    ele leva direto à linha do log. Sem `request` no contexto, como a view
    padrão do Django: consultar o usuário poderia falhar de novo."""
    html = render_to_string(template_name, {"request_id": get_request_id()})
    return HttpResponseServerError(html)
