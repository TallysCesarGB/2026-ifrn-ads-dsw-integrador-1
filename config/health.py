"""`GET /healthz/` para o healthcheck do Docker (#150).

É um middleware, e não uma view, para responder antes de tudo: o healthcheck
chama `http://localhost:5000/healthz/`, e com isso não passaria pelo
`ALLOWED_HOSTS` (Host: localhost) nem pelo redirecionamento para HTTPS.
Responde 200 se o banco aceita conexão e 503 se não.
"""

import logging

from django.db import connection
from django.http import HttpResponse

logger = logging.getLogger(__name__)

HEALTH_PATH = "/healthz/"


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path != HEALTH_PATH:
            return self.get_response(request)
        try:
            connection.ensure_connection()
        except Exception:
            logger.exception("Healthcheck: banco indisponível")
            return HttpResponse("db unavailable", status=503, content_type="text/plain")
        return HttpResponse("ok", content_type="text/plain")
