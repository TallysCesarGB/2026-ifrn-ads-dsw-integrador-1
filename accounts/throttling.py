"""Limites de requisições, no site e na API (#99, #148).

Duas camadas, as duas guardadas no cache (Redis em produção):

- Throttle por IP com os escopos do DRF (`login`, `register` em
  `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`). A API usa o
  `ScopedRateThrottle` direto nas views; o site reaproveita a mesma classe
  por `throttle_allows()`, então as taxas são as mesmas nos dois lados.
- Bloqueio por senha errada: depois de `LOGIN_FAILURE_LIMIT` falhas do mesmo
  IP para o mesmo e-mail, o login fica bloqueado por
  `LOGIN_FAILURE_WINDOW` segundos. O login certo zera a contagem.

Além do login e do cadastro (#148):

- Toda a API tem `AnonRateThrottle` e `UserRateThrottle` por padrão.
- `tmdb`: rotas que chamam a TMDB com a chave do projeto (busca, detalhe,
  streaming e rankings).
- `content`: criar conteúdo (indicação, comentário, mensagem no fórum).
- `actions`: curtir, recomendar, avaliar, salvar e seguir.

Na API, `throttle_scope` vale para todos os métodos e `write_throttle_scope`
só para os de escrita (o GET da mesma rota fica livre). No site, as views
usam o decorator `rate_limited`.
"""

import hashlib
from functools import wraps
from types import SimpleNamespace
from typing import TYPE_CHECKING
from typing import cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import redirect
from rest_framework.permissions import SAFE_METHODS
from rest_framework.throttling import BaseThrottle
from rest_framework.throttling import ScopedRateThrottle

from audit.receivers import record_login_failure

if TYPE_CHECKING:
    from rest_framework.views import APIView

LOCKOUT_MESSAGE = "Muitas tentativas de login. Tente de novo em alguns minutos."
REGISTER_LIMIT_MESSAGE = (
    "Muitas tentativas de cadastro a partir desta rede. Tente de novo mais tarde."
)
RATE_LIMIT_MESSAGE = (
    "Muitas requisições em pouco tempo. Espere um pouco e tente de novo."
)


def throttle_allows(request, scope):
    """Aplica o throttle do DRF de `scope` a uma view comum do Django.

    Conta a requisição como o `ScopedRateThrottle` da API conta, no mesmo
    cache e com a mesma taxa.
    """
    throttle = ScopedRateThrottle()
    # O throttle só lê `throttle_scope` da view; um namespace basta.
    view = cast("APIView", SimpleNamespace(throttle_scope=scope))
    return throttle.allow_request(request, view)


class WriteRateThrottle(ScopedRateThrottle):
    """`ScopedRateThrottle` que só conta os métodos de escrita, com o escopo
    em `write_throttle_scope`. Para rotas que listam (GET) e criam (POST)."""

    scope_attr = "write_throttle_scope"

    def allow_request(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        return super().allow_request(request, view)


def rate_limited(scope, *, methods=("POST",), ajax=True):
    """Aplica o escopo `scope` a uma view do site nos `methods` dados.

    Acima do limite, views AJAX (`ajax=True`) respondem 429 em JSON; as de
    formulário voltam para a mesma página com a mensagem de erro."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method in methods and not throttle_allows(request, scope):
                if ajax:
                    return JsonResponse(
                        {"error": RATE_LIMIT_MESSAGE, "detail": RATE_LIMIT_MESSAGE},
                        status=429,
                    )
                messages.error(request, RATE_LIMIT_MESSAGE)
                return redirect(request.get_full_path())
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def _failure_key(request, email):
    ident = BaseThrottle().get_ident(request)
    email = str(email or "").strip().lower()
    digest = hashlib.sha256(f"{ident}|{email}".encode()).hexdigest()
    return f"login-failures:{digest}"


def login_locked(request, email):
    """True se esse IP já errou a senha desse e-mail vezes demais."""
    failures = cache.get(_failure_key(request, email), 0)
    return failures >= settings.LOGIN_FAILURE_LIMIT


def register_login_failure(request, email):
    key = _failure_key(request, email)
    # A janela conta a partir da primeira falha; `add` não renova o prazo.
    cache.add(key, 0, timeout=settings.LOGIN_FAILURE_WINDOW)
    try:
        cache.incr(key)
    except ValueError:  # a chave expirou entre o add e o incr
        cache.set(key, 1, timeout=settings.LOGIN_FAILURE_WINDOW)
    email = str(email or "").strip()
    account = get_user_model().objects.filter(email__iexact=email).first()
    record_login_failure(account if email else None, email)


def clear_login_failures(request, email):
    cache.delete(_failure_key(request, email))
