"""Infraestrutura do tempo real (chat e notificações): serviço WebSocket
separado do Gunicorn, rota /ws/ no Traefik e Redis como channel layer."""

from pathlib import Path

import yaml
from django.conf import settings

ROOT = Path(__file__).resolve().parent.parent
PROD = yaml.safe_load((ROOT / "docker-compose.production.yml").read_text())["services"]
LOCAL = yaml.safe_load((ROOT / "docker-compose.local.yml").read_text())["services"]
DYNAMIC = yaml.safe_load((ROOT / "compose/production/traefik/dynamic.yml").read_text())[
    "http"
]


class TestProduction:
    def test_websocket_service_uses_the_django_image_and_its_own_start(self):
        ws = PROD["websocket"]
        assert ws["image"] == PROD["django"]["image"]
        assert ws["build"] == PROD["django"]["build"]
        assert ws["command"] == "/start-websocket"
        assert ws["restart"] == "unless-stopped"
        assert ws["depends_on"]["redis"]["condition"] == "service_healthy"
        assert "8001/healthz/" in " ".join(ws["healthcheck"]["test"])
        assert ws["env_file"] == PROD["django"]["env_file"]

    def test_start_script_runs_uvicorn_on_the_asgi_app(self):
        script = (ROOT / "compose/production/django/start-websocket").read_text()
        assert "exec uvicorn config.asgi:application" in script
        assert "--port 8001" in script
        assert "--proxy-headers" in script
        assert "--ws-ping-interval" in script
        dockerfile = (ROOT / "compose/production/django/Dockerfile").read_text()
        assert (
            "./compose/production/django/start-websocket /start-websocket" in dockerfile
        )

    def test_traefik_sends_only_ws_to_the_websocket_service(self):
        router = DYNAMIC["routers"]["websocket-router"]
        assert "PathPrefix(`/ws/`)" in router["rule"]
        assert router["service"] == "websocket"
        assert router["tls"]["certResolver"] == "letsencrypt"
        # Prioridade padrão do Traefik = tamanho da regra: /ws/ ganha do site.
        assert len(router["rule"]) > len(
            DYNAMIC["routers"]["web-secure-router"]["rule"],
        )
        servers = DYNAMIC["services"]["websocket"]["loadBalancer"]["servers"]
        assert servers == [{"url": "http://websocket:8001"}]

    def test_traefik_waits_for_the_websocket_service(self):
        assert (
            PROD["traefik"]["depends_on"]["websocket"]["condition"] == "service_healthy"
        )


class TestLocal:
    def test_local_has_redis_and_websocket_on_8001(self):
        assert "redis" in LOCAL
        assert "redis" in LOCAL["django"]["depends_on"]
        ws = LOCAL["websocket"]
        assert ws["command"] == "/start-websocket"
        assert "8001:8001" in ws["ports"]
        assert ws["environment"]["DJANGO_SETTINGS_MODULE"] == "config.settings.local"
        assert (ROOT / "compose/local/django/start-websocket").stat().st_mode & 0o111

    def test_local_csp_allows_the_websocket_port(self):
        text = (ROOT / "config/settings/local.py").read_text()
        assert 'append("ws://localhost:8001")' in text


def test_channel_layer_is_redis_outside_tests():
    text = (ROOT / "config/settings/base.py").read_text()
    assert '"BACKEND": "channels_redis.core.RedisChannelLayer"' in text
    assert settings.CHANNEL_LAYERS["default"]["BACKEND"] == (
        "channels.layers.InMemoryChannelLayer"
    )
