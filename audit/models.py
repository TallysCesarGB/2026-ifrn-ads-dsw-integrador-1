"""Trilha de auditoria: quem fez o quê, quando, de onde e com que resultado.

A tabela só aceita inclusão. Três camadas protegem o que já foi escrito:

1. o modelo recusa `save()` de registro existente e `delete()`;
2. um trigger no PostgreSQL recusa UPDATE e DELETE, mesmo por SQL
   (migration 0002);
3. os eventos são encadeados por HMAC (audit.chain): se alguém com acesso ao
   banco desligar o trigger e mexer numa linha, `audit_verify` aponta onde.
"""

from django.db import models
from django.utils import timezone


class Action(models.TextChoices):
    LOGIN = "auth.login", "Entrou na conta"
    LOGIN_FAILED = "auth.login_failed", "Falha de login"
    LOGOUT = "auth.logout", "Saiu da conta"
    PASSWORD_CHANGED = "auth.password_changed", "Senha alterada"
    PASSWORD_RESET_REQUESTED = (
        "auth.password_reset_requested",
        "Recuperação de senha pedida",
    )
    CODE_REJECTED = "auth.code_rejected", "Código do e-mail recusado"
    ACCOUNT_CREATED = "account.created", "Conta criada"
    ACCOUNT_ACTIVATED = "account.activated", "Conta ativada"
    ACCOUNT_UPDATED = "account.updated", "Conta ou perfil alterado"
    ACCOUNT_DELETED = "account.deleted", "Conta excluída"
    PERMISSION_CHANGED = "permission.changed", "Permissões alteradas"
    ACCESS_DENIED = "access.denied", "Acesso negado"
    LIMIT_EXCEEDED = "access.limit_exceeded", "Limite de requisições excedido"
    DATA_CREATED = "data.created", "Registro criado"
    DATA_UPDATED = "data.updated", "Registro alterado"
    DATA_DELETED = "data.deleted", "Registro excluído"
    ADMIN_VIEWED = "admin.viewed", "Página do admin consultada"
    AUDIT_EXPORTED = "audit.exported", "Trilha exportada"
    AUDIT_PURGED = "audit.purged", "Registros vencidos descartados"


class Outcome(models.TextChoices):
    SUCCESS = "success", "Sucesso"
    FAILURE = "failure", "Falha"
    DENIED = "denied", "Negado"


class Channel(models.TextChoices):
    SITE = "site", "Site"
    API = "api", "API"
    ADMIN = "admin", "Admin"
    SYSTEM = "system", "Sistema"


class ImmutableEventError(TypeError):
    """Tentativa de alterar ou apagar um evento já gravado."""


class AuditEvent(models.Model):
    created_at = models.DateTimeField("quando", default=timezone.now, editable=False)
    action = models.CharField("ação", max_length=40, choices=Action)
    outcome = models.CharField("resultado", max_length=10, choices=Outcome)
    channel = models.CharField("canal", max_length=10, choices=Channel)

    # Sem ForeignKey de propósito: o registro precisa sobreviver à exclusão da
    # conta, e um SET_NULL alteraria uma linha que não pode mudar.
    actor_id = models.BigIntegerField("id do autor", null=True, blank=True)
    actor_label = models.CharField("autor", max_length=150, blank=True)
    # Dono do dado afetado: é o que liga o evento à página "Atividade da conta".
    subject_id = models.BigIntegerField("id do titular", null=True, blank=True)
    target_type = models.CharField("tipo do alvo", max_length=60, blank=True)
    target_id = models.CharField("id do alvo", max_length=40, blank=True)
    target_label = models.CharField("alvo", max_length=255, blank=True)

    request_id = models.CharField("id da requisição", max_length=32, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)
    user_agent = models.CharField("navegador", max_length=255, blank=True)
    details = models.JSONField("detalhes", default=dict, blank=True)

    # Preenchidos uma única vez, logo depois do commit (audit.chain).
    sequence = models.BigIntegerField(
        "nº na cadeia",
        null=True,
        unique=True,
        editable=False,
    )
    previous_hash = models.CharField(max_length=64, blank=True, editable=False)
    hash = models.CharField(max_length=64, blank=True, editable=False)

    class Meta:
        verbose_name = "evento de auditoria"
        verbose_name_plural = "eventos de auditoria"
        ordering = ["-id"]
        # Sem permissões: nem "ver" pode ser dada a um grupo ou funcionário. A
        # trilha é só do superadmin (audit.access).
        default_permissions = ()
        indexes = [
            models.Index(fields=["created_at"], name="audit_created"),
            models.Index(fields=["action", "created_at"], name="audit_action"),
            models.Index(fields=["actor_id", "created_at"], name="audit_actor"),
            models.Index(fields=["subject_id", "-id"], name="audit_subject"),
            models.Index(fields=["target_type", "target_id"], name="audit_target"),
            models.Index(fields=["request_id"], name="audit_request"),
            models.Index(
                fields=["id"],
                condition=models.Q(sequence__isnull=True),
                name="audit_unsealed",
            ),
        ]

    def __str__(self):
        return f"{self.get_action_display()} ({self.actor_label or 'anônimo'})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableEventError("Eventos de auditoria não podem ser alterados.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableEventError("Eventos de auditoria não podem ser excluídos.")
