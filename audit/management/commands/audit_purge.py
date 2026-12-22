from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.utils import timezone

from audit.retention import purge


class Command(BaseCommand):
    help = "Descarta os eventos de auditoria que passaram do prazo de guarda."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=settings.AUDIT_RETENTION_DAYS,
            help="Prazo de guarda em dias (padrão: AUDIT_RETENTION_DAYS).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Só mostra quantos eventos seriam descartados.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        if days < 1:
            raise CommandError("O prazo precisa ser de pelo menos 1 dia.")
        cutoff = timezone.now() - timedelta(days=days)
        total = purge(cutoff, dry_run=options["dry_run"])
        verb = "seriam descartados" if options["dry_run"] else "descartados"
        self.stdout.write(f"{total} eventos {verb} (mais de {days} dias).")
