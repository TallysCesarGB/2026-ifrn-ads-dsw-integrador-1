# ruff: noqa: S311 -- dados fictícios: `random` com semente é intencional
"""Enche o banco da demo: contas, publicações e a trilha de auditoria.

Nada passa pelos sinais (`bulk_create`): eles gravariam na trilha que tudo
aconteceu agora, e não ao longo dos três meses.
"""

import logging
import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile
from audit.chain import seal_pending
from audit.chain import verify_chain
from audit.models import AuditEvent
from demo.guard import require_demo_database
from demo.story import DAYS
from demo.story import SEED
from demo.story import Story
from posts.management.commands.seed_demo_data import DEMO_COMMENTS
from posts.management.commands.seed_demo_data import DEMO_TITLES
from posts.models import Post

User = get_user_model()

# Senha pública, só do ambiente de demonstração (portas abertas só em localhost).
DEMO_PASSWORD = "cineclub123"  # noqa: S105
FIRST_NAMES = [
    "ana",
    "bruno",
    "carla",
    "diego",
    "elisa",
    "fabio",
    "gabi",
    "heitor",
    "iris",
    "joao",
    "karen",
    "leo",
    "marina",
    "nuno",
    "olivia",
    "paulo",
    "quiteria",
    "rafa",
    "sofia",
    "tiago",
    "ursula",
    "vitor",
    "wanda",
    "xavier",
    "yara",
    "zeca",
]
LAST_NAMES = ["alves", "barros", "costa"]
POSTS = 160


class Command(BaseCommand):
    help = "Gera os dados fictícios de auditoria e monitoramento (só na demo)."

    def handle(self, **options):
        require_demo_database()
        if AuditEvent.objects.filter(details__demo=True).exists():
            self.stdout.write("A demo já tem dados. Nada a fazer.")
            return
        rnd = random.Random(SEED)
        now = timezone.localtime()
        with transaction.atomic():
            people, admin, moderator = self._people(rnd, now)
            self._posts(rnd, now, people)
            story = Story([p for p in people if p.is_active], admin, moderator, now)
            for person in people:
                story.signup(person)
            AuditEvent.objects.bulk_create(story.build(), batch_size=1000)
        # Uma linha de log por evento selado encheria o terminal.
        logging.getLogger("cineclub.audit").setLevel(logging.WARNING)
        while seal_pending():
            pass
        report = verify_chain()
        self.stdout.write(
            f"{len(people)} contas, {POSTS} publicações e {report.checked} eventos. "
            f"Trilha íntegra: {'sim' if report.ok else 'NÃO'}.",
        )

    def _people(self, rnd, now):
        password = make_password(DEMO_PASSWORD)
        people = []
        for i, name in enumerate(f"{f}.{s}" for s in LAST_NAMES for f in FIRST_NAMES):
            age = rnd.uniform(0, DAYS) if i % 3 else rnd.uniform(DAYS, DAYS * 2)
            joined = now - timedelta(days=age)
            waiting = i in {4, 31}
            people.append(
                User(
                    username=name,
                    email=f"{name}@example.com",
                    password=password,
                    date_joined=joined,
                    is_active=not waiting,
                    awaiting_activation=waiting,
                    last_login=None
                    if waiting
                    else joined + (now - joined) * rnd.random(),
                ),
            )
        staff = {"password": password, "is_staff": True, "last_login": now}
        old = now - timedelta(days=DAYS * 2)
        admin = User(
            username="superdemo",
            email="superdemo@example.com",
            is_superuser=True,
            date_joined=old,
            **staff,
        )
        moderator = User(
            username="moderador",
            email="moderador@example.com",
            date_joined=old,
            **staff,
        )
        created = User.objects.bulk_create([*people, admin, moderator])
        Profile.objects.bulk_create(
            Profile(user=u, display_name=u.username.replace(".", " ").title())
            for u in created
        )
        return people, admin, moderator

    def _posts(self, rnd, now, people):
        active = [p for p in people if p.is_active]
        posts = Post.objects.bulk_create(
            Post(
                user=rnd.choice(active),
                comment=rnd.choice(DEMO_COMMENTS),
                **rnd.choice(DEMO_TITLES),
            )
            for _ in range(POSTS)
        )
        for post in posts:
            # O campo é `auto_now_add`: a data só muda depois de criado.
            post.created_at = now - timedelta(days=rnd.uniform(0, DAYS))
        Post.objects.bulk_update(posts, ["created_at"])
