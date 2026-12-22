from django.core.management.base import BaseCommand
from django.core.management.base import CommandError

from audit.chain import verify_chain

MAX_PROBLEMS_SHOWN = 20


class Command(BaseCommand):
    help = "Confere a cadeia da auditoria; termina com erro se algo foi alterado."

    def add_arguments(self, parser):
        parser.add_argument(
            "--expected-head",
            default="",
            help="Hash guardado fora do banco (do log): confere se ainda existe.",
        )

    def handle(self, *args, **options):
        report = verify_chain(options["expected_head"])
        self.stdout.write(
            f"{report.checked} eventos conferidos, {report.pending} aguardando selo.",
        )
        self.stdout.write(f"Ponta: nº {report.head_sequence} {report.head_hash}")
        if not report.ok:
            for problem in report.problems[:MAX_PROBLEMS_SHOWN]:
                self.stderr.write(self.style.ERROR(problem))
            raise CommandError(f"{len(report.problems)} problema(s) na trilha.")
        self.stdout.write(self.style.SUCCESS("Cadeia íntegra."))
