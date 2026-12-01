"""Limite de tentativas de login e cadastro, no site e na API (#99).

Duas camadas, as duas guardadas no cache (Redis em produção):

- Throttle por IP com os escopos do DRF (`login`, `register` em
  `REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]`). A API usa o
  `ScopedRateThrottle` direto nas views; o site reaproveita a mesma classe
  por `throttle_allows()`, então as taxas são as mesmas nos dois lados.
- Bloqueio por senha errada: depois de `LOGIN_FAILURE_LIMIT` falhas do mesmo
  IP para o mesmo e-mail, o login fica bloqueado por
  `LOGIN_FAILURE_WINDOW` segundos. O login certo zera a contagem.
"""

import hashlib
from types import SimpleNamespace

from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import BaseThrottle
from rest_framework.throttling import ScopedRateThrottle

LOCKOUT_MESSAGE = "Muitas tentativas de login. Tente de novo em alguns minutos."
REGISTER_LIMIT_MESSAGE = (
    "Muitas tentativas de cadastro a partir desta rede. Tente de novo mais tarde."
)


def throttle_allows(request, scope):
    """Aplica o throttle do DRF de `scope` a uma view comum do Django.

    Conta a requisição como o `ScopedRateThrottle` da API conta, no mesmo
    cache e com a mesma taxa.
    """
    throttle = ScopedRateThrottle()
    return throttle.allow_request(request, SimpleNamespace(throttle_scope=scope))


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


def clear_login_failures(request, email):
    cache.delete(_failure_key(request, email))
