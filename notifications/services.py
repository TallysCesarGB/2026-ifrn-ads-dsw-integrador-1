"""Criação, desfazer e entrega das notificações."""

from django.db.models import Q
from django.utils import timezone

from accounts.models import Block
from realtime.publish import send_to_users

from .models import Notification

# Tipos que representam um estado (curtiu, segue, recomendou): repetir a ação
# reaproveita a notificação em vez de empilhar várias iguais.
STATEFUL_KINDS = {
    Notification.Kind.FOLLOW,
    Notification.Kind.LIKE,
    Notification.Kind.RECOMMEND,
}


def unread_notifications_count(user_id: int) -> int:
    return Notification.objects.filter(
        recipient_id=user_id,
        read_at__isnull=True,
    ).count()


def notify(recipient, actor, kind, **targets):
    """Cria (ou reativa) a notificação e a envia em tempo real.

    Não notifica a própria pessoa nem quem está bloqueado por ela (ou a
    bloqueou)."""
    if recipient is None or recipient.pk == actor.pk:
        return None
    if Block.objects.between(recipient.pk, actor.pk):
        return None
    if kind in STATEFUL_KINDS:
        notification, created = Notification.objects.get_or_create(
            recipient=recipient,
            actor=actor,
            kind=kind,
            post=targets.get("post"),
        )
        if not created:
            # Desfez e refez: volta ao topo como nova, sem duplicar.
            notification.created_at = timezone.now()
            notification.read_at = None
            notification.save(update_fields=["created_at", "read_at"])
    else:
        notification = Notification.objects.create(
            recipient=recipient,
            actor=actor,
            kind=kind,
            **targets,
        )
    _push_new(notification)
    return notification


def withdraw(actor_id, kind, *, post_id=None, recipient_id=None):
    """Apaga a notificação de uma ação desfeita (descurtiu, deixou de seguir)
    e atualiza o sino de quem a tinha recebido."""
    qs = Notification.objects.filter(actor_id=actor_id, kind=kind, post_id=post_id)
    if recipient_id is not None:
        qs = qs.filter(recipient_id=recipient_id)
    recipients = set(qs.values_list("recipient_id", flat=True))
    if recipients:
        qs.delete()
        send_to_users(recipients, _counts_payload)


def mark_read(user, ids=None):
    """Marca como lidas (todas, ou só `ids`) e avisa as outras abas."""
    qs = Notification.objects.filter(recipient=user, read_at__isnull=True)
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    updated = qs.update(read_at=timezone.now())
    if updated:
        send_to_users([user.pk], _counts_payload)
    return updated


def for_user(user):
    """Notificações de `user`, sem as de quem foi bloqueado depois."""
    blocked = Block.objects.filter(
        Q(blocker=user) | Q(blocked=user),
    ).values_list("blocker_id", "blocked_id")
    hidden = {uid for pair in blocked for uid in pair} - {user.pk}
    return (
        Notification.objects.filter(recipient=user)
        .exclude(actor_id__in=hidden)
        .select_related("actor", "actor__profile", "post", "forum_message")
    )


def _counts_payload(user_id):
    return {
        "type": "notifications.read",
        "unread": {"notifications": unread_notifications_count(user_id)},
    }


def _push_new(notification):
    from .serializers import NotificationSerializer  # noqa: PLC0415

    data = NotificationSerializer(notification).data

    def payload(user_id):
        return {
            "type": "notification",
            "notification": data,
            "unread": {"notifications": unread_notifications_count(user_id)},
        }

    send_to_users([notification.recipient_id], payload)
