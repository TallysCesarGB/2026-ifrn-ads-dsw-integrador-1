from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "notifications"
    verbose_name = "Notificações"

    def ready(self):
        import notifications.receivers  # noqa: F401, PLC0415
