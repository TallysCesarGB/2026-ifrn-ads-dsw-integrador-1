"""Unicidade de e-mail e username sem diferenciar maiúsculas (#98).

Antes da constraint, resolve as duplicatas que a API deixou passar. Em cada
grupo, a conta mais antiga fica como está. Nas outras:

- e-mail repetido: o e-mail é apagado (a conta deixa de entrar por e-mail
  até alguém cadastrar outro pelo admin);
- username repetido: vira ``<username>_<id>``.

Cada mudança é impressa, para quem roda a migração saber quem avisar.
"""

import sys

from django.db import migrations
from django.db import models
from django.db.models import Count
from django.db.models.functions import Lower

USERNAME_MAX_LENGTH = 150


def _duplicate_keys(user_model, field):
    """Valores (em minúsculas) de `field` que aparecem em mais de uma conta."""
    qs = user_model.objects.all()
    if field == "email":
        qs = qs.exclude(email="")
    return list(
        qs.annotate(key=Lower(field))
        .values("key")
        .annotate(n=Count("pk"))
        .filter(n__gt=1)
        .values_list("key", flat=True),
    )


def _log(message):
    sys.stdout.write(f"\n  [#98] {message}")


def resolve_duplicates(apps, schema_editor):
    User = apps.get_model("users", "User")  # noqa: N806

    for key in _duplicate_keys(User, "email"):
        for user in User.objects.filter(email__iexact=key).order_by("pk")[1:]:
            _log(f"e-mail {user.email!r} removido da conta id={user.pk}")
            user.email = ""
            user.save(update_fields=["email"])

    for key in _duplicate_keys(User, "username"):
        for user in User.objects.filter(username__iexact=key).order_by("pk")[1:]:
            attempt = 0
            while True:
                suffix = f"_{user.pk}" + (f"_{attempt}" if attempt else "")
                new = user.username[: USERNAME_MAX_LENGTH - len(suffix)] + suffix
                if not User.objects.filter(username__iexact=new).exists():
                    break
                attempt += 1
            _log(f"username {user.username!r} da conta id={user.pk} virou {new!r}")
            user.username = new
            user.save(update_fields=["username"])


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("users", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(resolve_duplicates, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="users_user_email_ci_unique",
                violation_error_message="Esse e-mail já está cadastrado.",
            ),
        ),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                Lower("username"),
                name="users_user_username_ci_unique",
                violation_error_message="Esse username já está em uso.",
            ),
        ),
    ]
