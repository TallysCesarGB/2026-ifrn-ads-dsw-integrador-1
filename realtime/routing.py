from channels.routing import URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.urls import path

from .auth import RealtimeAuthMiddlewareStack
from .consumers import UserConsumer

websocket_urlpatterns = [
    path("ws/", UserConsumer.as_asgi()),
]


def websocket_application():
    """Pilha do WebSocket usada pelo config/asgi.py.

    Origin fora do ALLOWED_HOSTS é recusado: impede que outro site abra o
    WebSocket com o cookie de quem o visita (Cross-Site WebSocket Hijacking).
    Depois, a sessão (ou um ticket) identifica o usuário.
    """
    return AllowedHostsOriginValidator(
        RealtimeAuthMiddlewareStack(URLRouter(websocket_urlpatterns)),
    )
