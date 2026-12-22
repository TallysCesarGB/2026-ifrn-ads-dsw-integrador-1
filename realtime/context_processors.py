from django.conf import settings

from .counts import unread_counts


def realtime(request):
    """Endereço do WebSocket e totais de não lidas para a navbar."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    return {
        "WEBSOCKET_URL": settings.WEBSOCKET_URL,
        "unread": unread_counts(request.user.pk),
    }
