"""O que cada pessoa pode ver da trilha sobre a própria conta."""

from django.db.models import F
from django.db.models import Q
from rest_framework import serializers

from .models import Action
from .models import AuditEvent
from .models import Channel

ACCOUNT_ACTIONS = (
    Action.LOGIN,
    Action.LOGIN_FAILED,
    Action.LOGOUT,
    Action.PASSWORD_CHANGED,
    Action.PASSWORD_RESET_REQUESTED,
    Action.CODE_REJECTED,
    Action.ACCOUNT_CREATED,
    Action.ACCOUNT_ACTIVATED,
    Action.ACCOUNT_UPDATED,
    Action.PERMISSION_CHANGED,
)
CONTENT_ACTIONS = (Action.DATA_UPDATED, Action.DATA_DELETED)


def activity_for(user):
    """Segurança da conta, mais o que *outra* pessoa fez no conteúdo dela
    (o que ela mesma publica já está no perfil)."""
    by_someone_else = Q(actor_id__isnull=True) | ~Q(actor_id=F("subject_id"))
    return AuditEvent.objects.filter(
        Q(action__in=ACCOUNT_ACTIONS)
        | (Q(action__in=CONTENT_ACTIONS) & by_someone_else),
        subject_id=user.pk,
    ).order_by("-id")


def describe(event, user) -> dict:
    """Versão para o titular: sem o nome nem o IP de terceiros. A exceção é a
    falha de login ou de código, em que o IP é justamente o que ajuda a pessoa."""
    own = event.actor_id == user.pk
    if own:
        author = "Você"
    elif event.channel in {Channel.ADMIN, Channel.SYSTEM} and event.actor_id:
        author = "Equipe do CineClub"
    elif event.channel == Channel.SYSTEM:
        author = "Sistema"
    else:
        author = "Outra pessoa" if event.actor_id else "Não identificado"
    show_origin = own or event.action in {Action.LOGIN_FAILED, Action.CODE_REJECTED}
    return {
        "created_at": event.created_at,
        "action": event.action,
        "description": event.get_action_display(),
        "outcome": event.outcome,
        "channel": event.get_channel_display(),
        "author": author,
        "ip": event.ip if show_origin else None,
        "user_agent": event.user_agent if show_origin else "",
        "request_id": event.request_id,
    }


class ActivitySerializer(serializers.Serializer):
    created_at = serializers.DateTimeField()
    action = serializers.CharField()
    description = serializers.CharField()
    outcome = serializers.CharField()
    channel = serializers.CharField()
    author = serializers.CharField()
    ip = serializers.IPAddressField(allow_null=True)
    user_agent = serializers.CharField(allow_blank=True)
    request_id = serializers.CharField(allow_blank=True)

    def to_representation(self, instance):
        user = self.context["request"].user
        return super().to_representation(describe(instance, user))
