"""Telas do chat. O envio e as atualizações ao vivo ficam no chat.js, que usa
a API REST e o WebSocket; o servidor já entrega a página com a caixa de
entrada e as últimas mensagens (primeira pintura rápida e sem tela vazia)."""

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render

from accounts.models import Block

from . import services
from .api import MESSAGES_PAGE_SIZE

User = get_user_model()

TEMPLATE = "conversas/inbox.html"


def _inbox(user):
    return list(services.inbox(user))


@login_required
def inbox(request):
    return render(request, TEMPLATE, {"conversations": _inbox(request.user)})


@login_required
def conversation_detail(request, conversation_id):
    member = services.membership(request.user, conversation_id)
    if member is None:
        raise Http404
    others = services.other_members(member.conversation, request.user)
    other = others[0] if others else None
    page = list(
        services.visible_messages(member).order_by("-id")[: MESSAGES_PAGE_SIZE + 1],
    )
    has_more = len(page) > MESSAGES_PAGE_SIZE
    chat_messages = list(reversed(page[:MESSAGES_PAGE_SIZE]))
    services.mark_read(member)
    blocked = other is not None and Block.objects.between(request.user.pk, other.pk)
    return render(
        request,
        TEMPLATE,
        {
            "conversations": _inbox(request.user),
            "active_member": member,
            "active_id": member.conversation_id,
            "other": other,
            "chat_messages": chat_messages,
            "has_more": has_more,
            "blocked": blocked,
            "other_last_read": _other_last_read(member, other),
        },
    )


@login_required
def start_with(request, username):
    """Abre a conversa com `username`. Se ainda não existe, mostra a tela de
    conversa em branco: ela só é criada quando a primeira mensagem sai."""
    recipient = get_object_or_404(User, username=username, is_active=True)
    existing = services.find_direct(request.user, recipient)
    if existing is not None and services.membership(request.user, existing.pk):
        return redirect(existing)
    error = services.start_conversation_error(request.user, recipient)
    if error:
        messages.error(request, error)
        return redirect("accounts:profile", username=recipient.username)
    return render(
        request,
        TEMPLATE,
        {
            "conversations": _inbox(request.user),
            "other": recipient,
            "chat_messages": [],
            "draft": True,
        },
    )


def _other_last_read(member, other):
    if other is None:
        return 0
    return (
        member.conversation.members.filter(user=other)
        .values_list("last_read_message_id", flat=True)
        .first()
        or 0
    )
