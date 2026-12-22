from rest_framework import serializers

from posts.models import MEDIA_TYPE_CHOICES

from .models import MESSAGE_MAX_LENGTH
from .models import Message


class ChatUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    display_name = serializers.CharField(source="profile.display_name_or_username")
    avatar_url = serializers.CharField(source="profile.avatar_url")


class FilmSnapshotSerializer(serializers.Serializer):
    tmdb_id = serializers.IntegerField()
    media_type = serializers.CharField()
    title = serializers.CharField()
    poster_url = serializers.CharField(allow_null=True)
    url = serializers.CharField(source="film_url")


class MessageSerializer(serializers.ModelSerializer):
    sender = ChatUserSerializer(read_only=True)
    film = serializers.SerializerMethodField()
    is_removed = serializers.BooleanField(read_only=True)
    post_url = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = [
            "id",
            "conversation",
            "sender",
            "kind",
            "content",
            "film",
            "post_url",
            "client_id",
            "is_removed",
            "created_at",
        ]

    def get_film(self, obj) -> dict | None:
        if not obj.has_film or obj.is_removed:
            return None
        return FilmSnapshotSerializer(obj).data

    def get_post_url(self, obj) -> str | None:
        from django.urls import reverse  # noqa: PLC0415

        if obj.post_id and not obj.is_removed:
            return reverse("posts:detail", kwargs={"post_id": obj.post_id})
        return None


class MessageCreateSerializer(serializers.Serializer):
    """Texto, indicação de um título (tmdb_id + media_type) ou de um post."""

    content = serializers.CharField(
        max_length=MESSAGE_MAX_LENGTH,
        required=False,
        allow_blank=True,
        trim_whitespace=True,
    )
    tmdb_id = serializers.IntegerField(required=False, min_value=1)
    media_type = serializers.ChoiceField(choices=MEDIA_TYPE_CHOICES, required=False)
    post_id = serializers.IntegerField(required=False, min_value=1)
    client_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        has_film = "tmdb_id" in attrs or "media_type" in attrs
        if has_film and not ("tmdb_id" in attrs and "media_type" in attrs):
            raise serializers.ValidationError(
                "Para indicar um título, envie tmdb_id e media_type.",
            )
        if has_film and "post_id" in attrs:
            raise serializers.ValidationError(
                "Envie um título ou um post, não os dois.",
            )
        if not (attrs.get("content") or has_film or "post_id" in attrs):
            raise serializers.ValidationError("Escreva uma mensagem.")
        return attrs


class ConversationSerializer(serializers.Serializer):
    """Uma conversa vista por um participante (`ConversationMember` anotado
    por `services.inbox`)."""

    id = serializers.IntegerField(source="conversation_id")
    other = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    unread = serializers.IntegerField(default=0)
    last_read_message_id = serializers.IntegerField()

    def get_other(self, member) -> dict | None:
        others = getattr(member.conversation, "others", None)
        if others is None:
            others = list(
                member.conversation.members.exclude(
                    user_id=member.user_id,
                ).select_related(
                    "user__profile",
                ),
            )
        return ChatUserSerializer(others[0].user).data if others else None

    def get_last_message(self, member) -> dict | None:
        message = member.conversation.last_message
        if message is None or message.pk <= member.cleared_before_id:
            return None
        return {
            "id": message.pk,
            "sender_id": message.sender_id,
            "preview": message.preview,
            "created_at": message.created_at,
        }


class StartConversationSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)


class MarkReadSerializer(serializers.Serializer):
    message_id = serializers.IntegerField(required=False, min_value=1)
