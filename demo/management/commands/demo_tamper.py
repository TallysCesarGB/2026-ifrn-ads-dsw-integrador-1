"""Adultera um evento da trilha direto no banco, para mostrar que a conferência
percebe. `--undo` devolve o valor original."""

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import connection
from django.db import transaction

from audit.models import AuditEvent
from demo.guard import require_demo_database
from demo.story import ATTACKER_IP

FAKE_IP = "192.0.2.254"
TRIGGER = "ALTER TABLE audit_auditevent {} TRIGGER audit_event_append_only"


class Command(BaseCommand):
    help = "Troca o IP de um evento do ataque fictício (só na demo)."

    def add_arguments(self, parser):
        parser.add_argument("--undo", action="store_true")

    def handle(self, *, undo, **options):
        require_demo_database()
        before, after = (FAKE_IP, ATTACKER_IP) if undo else (ATTACKER_IP, FAKE_IP)
        event = AuditEvent.objects.filter(ip=before).order_by("sequence").first()
        if event is None or (
            not undo and AuditEvent.objects.filter(ip=FAKE_IP).exists()
        ):
            raise CommandError("Nada a fazer: rode o seed ou o --undo antes.")
        # É o que faria quem tem acesso total ao banco: desligar o trigger.
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(TRIGGER.format("DISABLE"))
            AuditEvent.objects.filter(pk=event.pk).update(ip=after)
            cursor.execute(TRIGGER.format("ENABLE"))
        self.stdout.write(
            f"Evento {event.sequence}: IP {before} trocado por {after}. "
            "Clique em Conferir integridade no painel.",
        )
