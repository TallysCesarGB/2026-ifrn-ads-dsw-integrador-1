from rest_framework import serializers
from rest_framework import status
from rest_framework.exceptions import APIException

from films import services as tmdb
from posts.models import MEDIA_TYPE_CHOICES

from .models import Rating


class TMDBUnavailable(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "Não foi possível confirmar o filme/série na TMDB."
    default_code = "tmdb_unavailable"


class RatingCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Rating
        fields = ["tmdb_id", "media_type", "score"]

    def validate(self, attrs):
        """Confirma na TMDB que o título existe, para um id inventado não
        entrar no ranking (#101)."""
        media_type = attrs.setdefault("media_type", "movie")
        try:
            tmdb.get_detail(media_type, attrs["tmdb_id"])
        except tmdb.TMDBNotFoundError as exc:
            raise serializers.ValidationError(
                {"tmdb_id": "Filme/série não encontrado na TMDB."},
            ) from exc
        except tmdb.TMDBError as exc:
            raise TMDBUnavailable from exc
        return attrs


class MediaTypeQuerySerializer(serializers.Serializer):
    """Valida o ?media_type= dos GETs de avaliação."""

    media_type = serializers.ChoiceField(choices=MEDIA_TYPE_CHOICES, default="movie")


class RatingSummarySerializer(serializers.Serializer):
    average = serializers.FloatField()
    total = serializers.IntegerField()


class MyRatingSerializer(serializers.Serializer):
    score = serializers.IntegerField(allow_null=True)
