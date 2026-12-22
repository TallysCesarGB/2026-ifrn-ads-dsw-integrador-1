"""Abre o contexto da requisição e registra o que só a resposta revela."""

import hashlib

from django.core.cache import cache

from .context import RequestContext
from .context import client_ip
from .context import current
from .context import is_admin_request
from .models import Action
from .models import Outcome
from .services import flush_deferred
from .services import record

REQUEST_ID_HEADER = "X-Request-ID"

REFUSALS = {
    403: Action.ACCESS_DENIED,
    429: Action.LIMIT_EXCEEDED,
}
# A mesma recusa, da mesma origem e na mesma rota, conta uma vez por minuto:
# um robô insistindo não pode encher a trilha (nem o disco).
REFUSAL_WINDOW_SECONDS = 60

HTTP_OK = 200
# Rotas de apoio do admin: não mostram dado de ninguém.
ADMIN_NOISE = {"jsi18n", "login", "logout", "autocomplete"}


class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ctx = RequestContext(request=request)
        token = current.set(ctx)
        try:
            response = self.get_response(request)
            _record_refusal(request, response)
            _record_admin_view(request, response)
            flush_deferred(ctx)
        finally:
            current.reset(token)
        response[REQUEST_ID_HEADER] = ctx.request_id
        return response


def route_of(request) -> str:
    """Padrão da rota (`posts/<int:post_id>/`), e não o caminho: o caminho da
    recuperação de senha, por exemplo, traz o token."""
    match = getattr(request, "resolver_match", None)
    return match.route if match else ""


def _record_refusal(request, response):
    action = REFUSALS.get(response.status_code)
    if action is None:
        return
    route = route_of(request)
    user = getattr(request, "user", None)
    who = user.pk if user is not None and user.is_authenticated else client_ip(request)
    digest = hashlib.sha256(f"{action}|{who}|{route}".encode()).hexdigest()
    if not cache.add(f"audit-refusal:{digest}", 1, timeout=REFUSAL_WINDOW_SECONDS):
        return
    record(
        action,
        outcome=Outcome.DENIED,
        details={"method": request.method, "route": route},
        after_response=True,
    )


def _record_admin_view(request, response):
    """Consultar dados de outras pessoas pelo admin também deixa rastro."""
    if (
        request.method != "GET"
        or response.status_code != HTTP_OK
        or not is_admin_request(request)
    ):
        return
    match = getattr(request, "resolver_match", None)
    user = getattr(request, "user", None)
    if match is None or match.url_name in ADMIN_NOISE or not (user and user.is_staff):
        return
    record(
        Action.ADMIN_VIEWED,
        details={"page": match.url_name or "", **match.captured_kwargs},
        after_response=True,
    )
