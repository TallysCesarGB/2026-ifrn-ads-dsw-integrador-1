"""
Lista contas cujo username não passa no validador do model (#97).

Antes da correção, o cadastro pelo site aceitava qualquer username (HTML, "/",
espaços). Este comando só mostra as contas afetadas; renomear fica a cargo de
quem administra, porque muda a URL do perfil e o @ que a pessoa usa.

Uso:
    python manage.py find_invalid_usernames
"""

from typing import cast

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand

User = get_user_model()


def invalid_usernames():
    """Devolve (id, username, e-mail) de cada conta com username inválido."""
    validator = User.username_validator
    max_length = cast(
        "int",
        User._meta.get_field("username").max_length,  # noqa: SLF001 -- API pública do Django
    )
    found = []
    for pk, username, email in User.objects.order_by("pk").values_list(
        "pk",
        "username",
        "email",
    ):
        try:
            validator(username)
        except ValidationError:
            found.append((pk, username, email))
            continue
        if not username or len(username) > max_length:
            found.append((pk, username, email))
    return found


class Command(BaseCommand):
    help = "Lista contas com username fora do padrão [\\w.@+-] (issue #97)."

    def handle(self, *args, **options):
        found = invalid_usernames()
        if not found:
            self.stdout.write(self.style.SUCCESS("Nenhum username inválido."))
            return
        self.stdout.write(
            self.style.WARNING(f"{len(found)} username(s) inválido(s):"),
        )
        for pk, username, email in found:
            self.stdout.write(f"  id={pk}  username={username!r}  email={email}")
