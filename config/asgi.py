"""ASGI do CineClub: serve o WebSocket (`/ws/`).

Em produção o HTTP continua no Gunicorn (WSGI); este app roda no serviço
`websocket` (Uvicorn), e o Traefik manda só `/ws/` para ele. Conexões
longas de WebSocket ficam longe dos workers que atendem as páginas.
"""

import os
import sys
from pathlib import Path

from django.core.asgi import get_asgi_application

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent
sys.path.append(str(BASE_DIR / "cineclub"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

# Carrega o Django antes de importar consumers e models.
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter  # noqa: E402

from realtime.routing import websocket_application  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": websocket_application(),
    },
)
