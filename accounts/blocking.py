"""Bloqueio entre usuários."""

from django.db import transaction
from django.db.models import Q

from .models import Block
from .models import Follow


@transaction.atomic
def block_user(blocker, blocked):
    """Bloqueia e desfaz os follows nas duas direções. Idempotente."""
    if blocker.pk == blocked.pk:
        msg = "Você não pode bloquear a si mesmo."
        raise ValueError(msg)
    Block.objects.get_or_create(blocker=blocker, blocked=blocked)
    # Um a um (e não .delete() em massa) para os sinais retirarem as
    # notificações de follow.
    for follow in Follow.objects.filter(
        Q(follower=blocker, followed=blocked) | Q(follower=blocked, followed=blocker),
    ):
        follow.delete()


def unblock_user(blocker, blocked):
    Block.objects.filter(blocker=blocker, blocked=blocked).delete()


def is_blocked(user_a, user_b):
    return Block.objects.between(user_a.pk, user_b.pk)
