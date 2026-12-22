"""O Debug Toolbar e o DEBUG=True nunca podem chegar ao deploy (EC2)."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SCRIPT = """
import json
from django.conf import settings
print(json.dumps({
    "debug": settings.DEBUG,
    "apps": settings.INSTALLED_APPS,
    "middleware": settings.MIDDLEWARE,
    "email_backend": settings.EMAIL_BACKEND,
    "request_handlers": settings.LOGGING["loggers"]["django.request"]["handlers"],
    "log_formatter": settings.LOGGING["formatters"]["json"]["()"],
    "servers": [s["url"] for s in settings.SPECTACULAR_SETTINGS["SERVERS"]],
}))
"""


def _load_production_settings(**extra_env):
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.production",
        "DJANGO_SECRET_KEY": "x" * 50,
        "DJANGO_ADMIN_URL": "admcc/",
        "DJANGO_ALLOWED_HOSTS": "cineclub.test,www.cineclub.test",
        "DATABASE_URL": "postgres://u:p@localhost:5432/db",
        **extra_env,
    }
    # `None` remove a variável do ambiente (para testar as obrigatórias).
    env = {key: value for key, value in env.items() if value is not None}
    out = subprocess.run(  # noqa: S603 (comando fixo, sem entrada externa)
        [sys.executable, "-c", f"import django; django.setup()\n{SCRIPT}"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_production_has_no_debug_toolbar():
    data = _load_production_settings()
    assert data["debug"] is False
    assert "debug_toolbar" not in data["apps"]
    assert not any("debug_toolbar" in m for m in data["middleware"])


def test_production_ignores_django_debug_env():
    assert _load_production_settings(DJANGO_DEBUG="True")["debug"] is False


def test_production_image_pins_production_settings():
    dockerfile = (ROOT / "compose/production/django/Dockerfile").read_text()
    assert "ENV DJANGO_SETTINGS_MODULE=config.settings.production" in dockerfile
