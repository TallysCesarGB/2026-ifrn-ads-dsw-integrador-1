from django.apps import AppConfig


class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "audit"
    verbose_name = "Auditoria"

    def ready(self):
        from . import receivers  # noqa: PLC0415

        receivers.connect()
