"""Regras do chat: quem pode falar com quem, envio, leitura e exclusão.

Toda mudança é publicada em tempo real *depois* do commit
(realtime.publish), para os navegadores dos participantes.
"""

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.db import transaction
from django.db.models import Count
from django.db.models import Exists
from django.db.models import OuterRef
from django.db.models import Prefetch
from django.db.models import Q
from django.db.models import Subquery
from django.db.models.functions import Coalesce
from django.db.models.functions import Greatest
from django.utils import timezone

from accounts.models import Block
from accounts.models import Follow
from accounts.models import Profile
from realtime.publish import send_to_users

from .models import Conversation
from .models import ConversationMember
from .models import Message
from .models import direct_key

User = get_user_model()

Privacy = Profile.MessagePrivacy


class MessagingError(Exception):
    """Ação recusada por uma regra do chat; a mensagem vai para o usuário."""


# ---------------------------------------------------------------- permissões


def start_conversation_error(sender, recipient) -> str | None:
    """Motivo para `sender` não poder *começar* conversa com `recipient`,
    ou None se pode. Conversas que já existem seguem valendo, salvo bloqueio."""
    if sender.pk == recipient.pk:
        return "Você não pode mandar mensagem para si mesmo."
    if not recipient.is_active:
        return "Este perfil não está disponível."
    if Block.objects.between(sender.pk, recipient.pk):
        return "Não é possível mandar mensagem para este perfil."
    privacy = recipient.profile.message_privacy
    if privacy == Privacy.NOBODY:
        return f"@{recipient.username} não recebe mensagens."
    if (
        privacy == Privacy.FOLLOWING
        and not Follow.objects.filter(
            follower=recipient,
            followed=sender,
        ).exists()
    ):
        return f"@{recipient.username} só recebe mensagens de quem segue."
    return None


def find_direct(user_a, user_b):
    return Conversation.objects.filter(
        direct_key=direct_key(user_a.pk, user_b.pk),
    ).first()


def get_or_create_direct(sender, recipient):
    """Conversa entre os dois, criando-a se for permitido. Devolve
    (conversa, criada)."""
    existing = find_direct(sender, recipient)
    if existing is not None:
        if Block.objects.between(sender.pk, recipient.pk):
            raise MessagingError("Não é possível mandar mensagem para este perfil.")
        return existing, False
    error = start_conversation_error(sender, recipient)
    if error:
        raise MessagingError(error)
    try:
        with transaction.atomic():
            conversation = Conversation.objects.create(
                direct_key=direct_key(sender.pk, recipient.pk),
            )
            ConversationMember.objects.bulk_create(
                [
                    ConversationMember(conversation=conversation, user=sender),
                    ConversationMember(conversation=conversation, user=recipient),
                ],
            )
    except IntegrityError:
        # As duas pessoas abriram a conversa ao mesmo tempo.
        return find_direct(sender, recipient), False
    return conversation, True


def membership(user, conversation_id):
    """Participação de `user` na conversa, ou None (quem não participa não
    deve nem saber que a conversa existe: as views respondem 404)."""
    return (
        ConversationMember.objects.select_related("conversation")
        .filter(user=user, conversation_id=conversation_id)
        .first()
    )


def other_members(conversation, user):
    return [
        m.user
        for m in conversation.members.select_related("user__profile")
        if m.user_id != user.pk
    ]


def typing_recipients(user_id, conversation_id) -> list[int]:
    """Quem deve ver "digitando…": os outros participantes, se `user_id`
    participa e ninguém bloqueou ninguém."""
    member_ids = list(
        ConversationMember.objects.filter(conversation_id=conversation_id).values_list(
            "user_id",
            flat=True,
        ),
    )
    if user_id not in member_ids:
        return []
    others = [uid for uid in member_ids if uid != user_id]
    return [uid for uid in others if not Block.objects.between(user_id, uid)]


# ---------------------------------------------------------------- leitura


def _unread_messages(user_id):
    """Subquery: mensagens dos outros depois do que `user_id` leu/apagou."""
    return Message.objects.filter(
        conversation=OuterRef("conversation"),
        id__gt=Greatest(
            OuterRef("last_read_message_id"),
            OuterRef("cleared_before_id"),
        ),
        removed_at__isnull=True,
    ).exclude(sender_id=user_id)


def unread_conversations_count(user_id: int) -> int:
    """Quantas conversas têm mensagem nova (o número no ícone da navbar)."""
    return (
        ConversationMember.objects.filter(user_id=user_id)
        .filter(Exists(_unread_messages(user_id)))
        .count()
    )


def inbox(user):
    """Conversas de `user`, mais recentes primeiro, com a prévia, o outro
    participante e quantas mensagens não lidas (número fixo de consultas)."""
    unread = (
        _unread_messages(user.pk)
        .order_by()
        .values("conversation")
        .annotate(n=Count("id"))
        .values("n")
    )
    others = ConversationMember.objects.exclude(user=user).select_related(
        "user__profile",
    )
    return (
        ConversationMember.objects.filter(
            user=user,
            hidden=False,
            conversation__last_message__isnull=False,
        )
        .select_related("conversation__last_message")
        .prefetch_related(
            Prefetch("conversation__members", queryset=others, to_attr="others"),
        )
        .annotate(unread=Coalesce(Subquery(unread), 0))
        .order_by("-conversation__last_message_at", "-id")
    )


def visible_messages(member):
    """Mensagens que `member` pode ver (depois do que apagou para si)."""
    return Message.objects.filter(
        conversation_id=member.conversation_id,
        id__gt=member.cleared_before_id,
    ).select_related("sender__profile")


# ---------------------------------------------------------------- envio


def send_message(  # noqa: PLR0913
    member,
    *,
    content="",
    kind=Message.Kind.TEXT,
    film=None,
    post=None,
    client_id=None,
):
    """Grava a mensagem de `member.user` e a publica para os participantes.

    `film` é o dicionário já confirmado na TMDB (tmdb_id, media_type, title,
    poster_url) para indicações; `post`, a indicação compartilhada. Repetir
    o mesmo `client_id` devolve a mensagem já gravada (idempotente).
    """
    sender = member.user
    conversation = member.conversation
    if client_id is not None:
        existing = Message.objects.filter(sender=sender, client_id=client_id).first()
        if existing is not None:
            return existing, False
    for other in other_members(conversation, sender):
        if Block.objects.between(sender.pk, other.pk):
            raise MessagingError("Não é possível mandar mensagem para este perfil.")

    content = (content or "").strip()
    fields = {"content": content, "kind": kind, "client_id": client_id}
    if post is not None:
        fields.update(
            kind=Message.Kind.POST,
            post=post,
            tmdb_id=post.tmdb_id,
            media_type=post.media_type,
            title=post.title,
            poster_url=post.poster_url,
        )
    elif film is not None:
        fields.update(kind=Message.Kind.RECOMMENDATION, **film)
    elif not content:
        raise MessagingError("Escreva uma mensagem.")

    with transaction.atomic():
        try:
            with transaction.atomic():
                message = Message.objects.create(
                    conversation=conversation,
                    sender=sender,
                    **fields,
                )
        except IntegrityError:
            # Mesmo client_id enviado duas vezes ao mesmo tempo.
            return Message.objects.get(sender=sender, client_id=client_id), False
        Conversation.objects.filter(pk=conversation.pk).update(
            last_message=message,
            last_message_at=message.created_at,
        )
        # Quem envia já leu tudo até aqui; a conversa reaparece para quem a
        # tinha apagado.
        ConversationMember.objects.filter(pk=member.pk).update(
            last_read_message_id=message.pk,
            hidden=False,
        )
        ConversationMember.objects.filter(conversation=conversation).exclude(
            pk=member.pk,
        ).update(hidden=False)
        _publish_message(message)
    return message, True


def _publish_message(message):
    from .serializers import MessageSerializer  # noqa: PLC0415

    data = MessageSerializer(message).data
    member_ids = list(
        ConversationMember.objects.filter(
            conversation_id=message.conversation_id,
        ).values_list("user_id", flat=True),
    )

    def payload(user_id):
        return {
            "type": "message",
            "conversation": message.conversation_id,
            "message": data,
            "unread": {"messages": unread_conversations_count(user_id)},
        }

    send_to_users(member_ids, payload)


def mark_read(member, message_id=None):
    """Marca como lido até `message_id` (ou até a última mensagem). Avisa as
    outras abas da pessoa e mostra "visto" para quem enviou."""
    last_id = member.conversation.last_message_id or 0
    target = min(message_id or last_id, last_id)
    if target <= member.last_read_message_id:
        return member.last_read_message_id
    ConversationMember.objects.filter(pk=member.pk).update(last_read_message_id=target)
    member.last_read_message_id = target
    user = member.user
    send_to_users(
        [user.pk],
        lambda uid: {
            "type": "conversation.read",
            "conversation": member.conversation_id,
            "unread": {"messages": unread_conversations_count(uid)},
        },
    )
    others = [u.pk for u in other_members(member.conversation, user)]
    send_to_users(
        others,
        {
            "type": "read_receipt",
            "conversation": member.conversation_id,
            "user": user.username,
            "message_id": target,
        },
    )
    return target


def remove_message(message, user):
    """Apaga para todos (só quem enviou). O texto sai do banco: fica só o
    registro de que existiu uma mensagem."""
    if message.sender_id != user.pk:
        raise MessagingError("Você só pode apagar as suas mensagens.")
    if message.is_removed:
        return message
    message.removed_at = timezone.now()
    message.content = ""
    message.save(update_fields=["removed_at", "content"])
    member_ids = list(
        ConversationMember.objects.filter(
            conversation_id=message.conversation_id,
        ).values_list("user_id", flat=True),
    )
    send_to_users(
        member_ids,
        lambda uid: {
            "type": "message.removed",
            "conversation": message.conversation_id,
            "message_id": message.pk,
            "unread": {"messages": unread_conversations_count(uid)},
        },
    )
    return message


def hide_conversation(member):
    """ "Apagar conversa" só para mim: some da caixa de entrada com o histórico."""
    last_id = member.conversation.last_message_id or 0
    ConversationMember.objects.filter(pk=member.pk).update(
        hidden=True,
        cleared_before_id=last_id,
        last_read_message_id=Greatest("last_read_message_id", last_id),
    )
    send_to_users(
        [member.user_id],
        lambda uid: {
            "type": "conversation.hidden",
            "conversation": member.conversation_id,
            "unread": {"messages": unread_conversations_count(uid)},
        },
    )


# ---------------------------------------------------------------- destinatários


RECIPIENTS_LIMIT = 20


def recipients_for(user, query=""):
    """Para quem `user` pode mandar uma indicação no privado: conversas
    recentes e pessoas que ele segue, filtradas pelo texto digitado."""
    recent_ids = list(
        ConversationMember.objects.filter(
            conversation__members__user=user,
            conversation__last_message__isnull=False,
        )
        .exclude(user=user)
        .order_by("-conversation__last_message_at")
        .values_list("user_id", flat=True)[:RECIPIENTS_LIMIT],
    )
    following_ids = set(
        Follow.objects.filter(follower=user).values_list("followed_id", flat=True),
    )
    candidates = User.objects.filter(
        Q(pk__in=recent_ids) | Q(pk__in=following_ids),
        is_active=True,
    ).select_related("profile")
    query = query.strip().lstrip("@")
    if query:
        candidates = candidates.filter(
            Q(username__icontains=query) | Q(profile__display_name__icontains=query),
        )
    blocked = set()
    for blocker, blocked_id in Block.objects.filter(
        Q(blocker=user) | Q(blocked=user),
    ).values_list("blocker_id", "blocked_id"):
        blocked.add(blocked_id if blocker == user.pk else blocker)
    followers_ids = set(
        Follow.objects.filter(followed=user).values_list("follower_id", flat=True),
    )
    recent_rank = {uid: i for i, uid in enumerate(recent_ids)}
    result = []
    for person in candidates:
        if person.pk in blocked:
            continue
        has_conversation = person.pk in recent_rank
        privacy = person.profile.message_privacy
        allowed = (
            has_conversation
            or privacy == Privacy.EVERYONE
            or (privacy == Privacy.FOLLOWING and person.pk in followers_ids)
        )
        if allowed:
            result.append(person)
    result.sort(key=lambda p: (recent_rank.get(p.pk, len(recent_rank)), p.username))
    return result[:RECIPIENTS_LIMIT]
