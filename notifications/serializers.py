from rest_framework import serializers

from .models import Notification


class NotificationActorSerializer(serializers.Serializer):
    username = serializers.CharField()
    display_name = serializers.CharField(source="profile.display_name_or_username")
    avatar_url = serializers.CharField(source="profile.avatar_url")


class NotificationSerializer(serializers.ModelSerializer):
    actor = NotificationActorSerializer(read_only=True)
    text = serializers.CharField(read_only=True)
    url = serializers.CharField(source="get_absolute_url", read_only=True)
    is_read = serializers.BooleanField(read_only=True)
    post_title = serializers.SerializerMethodField()
    snippet = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
            "id",
            "kind",
            "actor",
            "text",
            "url",
            "post_title",
            "snippet",
            "is_read",
            "created_at",
        ]

    def get_post_title(self, obj) -> str | None:
        return obj.post.title if obj.post_id else None

    def get_snippet(self, obj) -> str | None:
        """Trecho do comentário ou da resposta, para a notificação se explicar."""
        if obj.comment_id:
            return obj.comment.content[:120]
        if obj.forum_message_id and not obj.forum_message.is_removed:
            return obj.forum_message.content[:120]
        return None
