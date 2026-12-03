from rest_framework import serializers
from rest_framework import status
from rest_framework.exceptions import APIException

from films import services as tmdb

from .models import Comment
from .models import Post
from .services import confirm_title


class TMDBUnavailable(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "Não foi possível confirmar o filme/série na TMDB."
    default_code = "tmdb_unavailable"


class PostSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    avatar_url = serializers.CharField(source="user.profile.avatar_url", read_only=True)
    likes_count = serializers.IntegerField(read_only=True)
    comments_count = serializers.IntegerField(read_only=True)
    is_liked = serializers.BooleanField(read_only=True, default=False)
    recommendations_count = serializers.IntegerField(read_only=True)
    is_recommended = serializers.BooleanField(read_only=True, default=False)
    # Só no feed: quem você segue e recomendou este post por último (#45).
    recommended_by = serializers.CharField(
        source="recommended_by_username",
        read_only=True,
        default=None,
    )

    class Meta:
        model = Post
        fields = [
            "id",
            "user",
            "username",
            "avatar_url",
            "tmdb_id",
            "media_type",
            "title",
            "poster_url",
            "comment",
            "likes_count",
            "comments_count",
            "is_liked",
            "recommendations_count",
            "is_recommended",
            "recommended_by",
            "created_at",
        ]
        # Título e pôster vêm da TMDB, não de quem chama a API (#103).
        read_only_fields = ["id", "user", "title", "poster_url", "created_at"]

    def validate(self, attrs):
        media_type = attrs.get("media_type", "movie")
        try:
            attrs.update(confirm_title(media_type, attrs["tmdb_id"]))
        except tmdb.TMDBNotFoundError as exc:
            raise serializers.ValidationError(
                {"tmdb_id": "Filme/série não encontrado na TMDB."},
            ) from exc
        except tmdb.TMDBError as exc:
            raise TMDBUnavailable from exc
        return attrs

    def create(self, validated_data):
        validated_data["user"] = self.context["request"].user
        return super().create(validated_data)


class CommentSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    avatar_url = serializers.CharField(source="user.profile.avatar_url", read_only=True)

    class Meta:
        model = Comment
        fields = [
            "id",
            "post",
            "user",
            "username",
            "avatar_url",
            "content",
            "created_at",
        ]
        read_only_fields = ["id", "post", "user", "created_at"]


class LikeActionSerializer(serializers.Serializer):
    liked = serializers.BooleanField()
    likes_count = serializers.IntegerField()


class RecommendActionSerializer(serializers.Serializer):
    recommended = serializers.BooleanField()
    recommendations_count = serializers.IntegerField()
