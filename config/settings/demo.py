"""Ambiente de apresentação (branch `demo`): local, com dados fictícios."""

from .local import *  # noqa: F403
from .local import CONTENT_SECURITY_POLICY
from .local import INSTALLED_APPS
from .local import MIDDLEWARE

# A barra de debug cobriria o painel na apresentação.
INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "debug_toolbar"] + ["demo"]
MIDDLEWARE = [name for name in MIDDLEWARE if not name.startswith("debug_toolbar")]

# Sem o serviço WebSocket, o site consulta a API de tempos em tempos.
WEBSOCKET_URL = ""
CONTENT_SECURITY_POLICY["connect-src"].remove("ws://localhost:8001")
