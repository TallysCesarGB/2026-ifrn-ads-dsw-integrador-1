"""API REST do chat. O site usa a mesma API (sessão + CSRF); o tempo real
só entrega os eventos (ver realtime)."""

from django.contrib.auth import get_user_model
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework import permissions
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from films import services as tmdb
from films.api import TMDBUnavailable
from posts.models import Post
from posts.services import confirm_title

from . import services
from .models import Message
from .serializers import ChatUserSerializer
from .serializers import ConversationSerializer
from .serializers import MarkReadSerializer
from .serializers import MessageCreateSerializer
from .serializers import MessageSerializer
from .serializers import StartConversationSerializer

User = get_user_model()

MESSAGES_PAGE_SIZE = 30
CATCH_UP_LIMIT = 200


def _member_or_404(request, conversation_id):
    member = services.membership(request.user, conversation_id)
    if member is None:
        raise Http404
    return member


def _messaging_error(exc):
    return PermissionDenied(str(exc))


class ConversationListView(generics.ListAPIView):
    """GET /api/v1/conversations/ — caixa de entrada.
    POST {username} abre (ou reabre) a conversa com a pessoa."""

    serializer_class = ConversationSerializer
    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "actions"

    def get_queryset(self):
        return services.inbox(self.request.user)

    @extend_schema(
        request=StartConversationSerializer,
        responses=ConversationSerializer,
    )
    def post(self, request):
        serializer = StartConversationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"].lstrip("@")
        recipient = get_object_or_404(User, username__iexact=username, is_active=True)
        try:
            conversation, created = services.get_or_create_direct(
                request.user,
                recipient,
            )
        except services.MessagingError as exc:
            raise _messaging_error(exc) from exc
        member = services.membership(request.user, conversation.pk)
        return Response(
            ConversationSerializer(member).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ConversationDetailView(APIView):
    """GET /api/v1/conversations/{id}/; DELETE apaga a conversa só para você."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    @extend_schema(responses=ConversationSerializer)
    def get(self, request, conversation_id):
        member = _member_or_404(request, conversation_id)
        return Response(ConversationSerializer(member).data)

    @extend_schema(responses={204: None})
    def delete(self, request, conversation_id):
        services.hide_conversation(_member_or_404(request, conversation_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class MessageListView(APIView):
    """GET /api/v1/conversations/{id}/messages/ — `?before=<id>` pagina para
    trás (30 por vez); `?after=<id>` traz o que chegou depois (sincronizar
    ao reconectar o WebSocket). POST envia texto, título ou post."""

    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "messages"

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "before",
                int,
                description="Mensagens anteriores a este id",
            ),
            OpenApiParameter(
                "after",
                int,
                description="Mensagens posteriores a este id",
            ),
        ],
        responses=MessageSerializer(many=True),
    )
    def get(self, request, conversation_id):
        member = _member_or_404(request, conversation_id)
        qs = services.visible_messages(member)
        after = _int_param(request, "after")
        before = _int_param(request, "before")
        if after is not None:
            messages = list(qs.filter(id__gt=after).order_by("id")[:CATCH_UP_LIMIT])
            has_more = len(messages) == CATCH_UP_LIMIT
        else:
            if before is not None:
                qs = qs.filter(id__lt=before)
            page = list(qs.order_by("-id")[: MESSAGES_PAGE_SIZE + 1])
            has_more = len(page) > MESSAGES_PAGE_SIZE
            messages = list(reversed(page[:MESSAGES_PAGE_SIZE]))
        return Response(
            {
                "results": MessageSerializer(messages, many=True).data,
                "has_more": has_more,
            },
        )

    @extend_schema(request=MessageCreateSerializer, responses=MessageSerializer)
    def post(self, request, conversation_id):
        member = _member_or_404(request, conversation_id)
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        film = post = None
        if "post_id" in data:
            post = Post.objects.filter(pk=data["post_id"]).first()
            if post is None:
                raise ValidationError({"post_id": "Indicação não encontrada."})
        elif "tmdb_id" in data:
            film = _confirmed_film(data["media_type"], data["tmdb_id"])
        try:
            message, created = services.send_message(
                member,
                content=data.get("content", ""),
                film=film,
                post=post,
                client_id=data.get("client_id"),
            )
        except services.MessagingError as exc:
            raise _messaging_error(exc) from exc
        return Response(
            MessageSerializer(message).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class MessageDetailView(APIView):
    """DELETE /api/v1/conversations/{id}/messages/{message_id}/ — apaga para
    todos (só quem enviou)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    @extend_schema(responses={204: None})
    def delete(self, request, conversation_id, message_id):
        member = _member_or_404(request, conversation_id)
        message = get_object_or_404(
            Message,
            pk=message_id,
            conversation_id=member.conversation_id,
        )
        try:
            services.remove_message(message, request.user)
        except services.MessagingError as exc:
            raise _messaging_error(exc) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConversationReadView(APIView):
    """POST /api/v1/conversations/{id}/read/ — lido até `message_id` (ou tudo)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    @extend_schema(request=MarkReadSerializer, responses=MarkReadSerializer)
    def post(self, request, conversation_id):
        member = _member_or_404(request, conversation_id)
        serializer = MarkReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        last_read = services.mark_read(
            member,
            serializer.validated_data.get("message_id"),
        )
        return Response({"message_id": last_read})


class RecipientsView(APIView):
    """GET /api/v1/conversations/recipients/?q= — para quem você pode mandar
    uma indicação no privado (conversas recentes e quem você segue)."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        parameters=[OpenApiParameter("q", str, required=False)],
        responses=ChatUserSerializer(many=True),
    )
    def get(self, request):
        people = services.recipients_for(
            request.user,
            request.query_params.get("q", "")[:50],
        )
        return Response(ChatUserSerializer(people, many=True).data)


def _int_param(request, name):
    value = request.query_params.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise ValidationError({name: "Informe um número."}) from None


def _confirmed_film(media_type, tmdb_id):
    try:
        info = confirm_title(media_type, tmdb_id)
    except tmdb.TMDBNotFoundError as exc:
        raise ValidationError(
            {"tmdb_id": "Filme/série não encontrado na TMDB."},
        ) from exc
    except tmdb.TMDBError as exc:
        raise TMDBUnavailable from exc
    return {"tmdb_id": tmdb_id, "media_type": media_type, **info}
