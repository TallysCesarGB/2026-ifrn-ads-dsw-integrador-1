"""Totais de não lidos que aparecem na navbar (sino e mensagens).

Uma consulta só (duas subconsultas), porque roda em toda página logada.
"""

from django.contrib.auth import get_user_model
from django.db.models import Count
from django.db.models import Exists
from django.db.models import IntegerField
from django.db.models import Subquery
from django.db.models.functions import Coalesce


def unread_counts(user_id: int) -> dict[str, int]:
    from conversas.models import ConversationMember  # noqa: PLC0415
    from conversas.services import _unread_messages  # noqa: PLC0415
    from notifications.models import Notification  # noqa: PLC0415

    notifications = (
        Notification.objects.filter(recipient_id=user_id, read_at__isnull=True)
        .order_by()
        .values("recipient")
        .annotate(n=Count("pk"))
        .values("n")
    )
    conversations = (
        ConversationMember.objects.filter(user_id=user_id)
        .filter(Exists(_unread_messages(user_id)))
        .order_by()
        .values("user")
        .annotate(n=Count("pk"))
        .values("n")
    )
    row = (
        get_user_model()
        .objects.filter(pk=user_id)
        .values(
            unread_notifications=Coalesce(
                Subquery(notifications, output_field=IntegerField()),
                0,
            ),
            unread_messages=Coalesce(
                Subquery(conversations, output_field=IntegerField()),
                0,
            ),
        )
        .first()
    )
    if row is None:
        return {"notifications": 0, "messages": 0}
    # `notifications` é o related_name do modelo Notification: não dá para
    # anotar com esse nome.
    return {
        "notifications": row["unread_notifications"],
        "messages": row["unread_messages"],
    }
