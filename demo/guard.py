from django.core.management.base import CommandError
from django.db import connection

DATABASE = "cineclub_demo"


def require_demo_database():
    """A trilha de auditoria não aceita exclusão: dados fictícios gravados no
    banco de verdade ficariam lá."""
    name = connection.settings_dict["NAME"]
    if name not in {DATABASE, f"test_{DATABASE}"}:
        raise CommandError(
            f"Este comando só roda no banco {DATABASE} (o atual é {name}). "
            "Use `make demo-up`.",
        )
