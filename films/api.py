from django.db import transaction
from django.utils.decorators import method_decorator
from drf_spectacular.utils import OpenApiParameter
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .serializers import FilmDetailSerializer
from .serializers import FilmSearchResultSerializer
from .serializers import RankingSerializer
from .serializers import StreamingSerializer


class TMDBUnavailable(APIException):
    """A TMDB não respondeu (rede, timeout ou 5xx). Diferente de 404: o
    título pode existir e o cliente pode tentar de novo (#147)."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "A TMDB não respondeu. Tente de novo em instantes."
    default_code = "tmdb_unavailable"


class FilmSearchView(APIView):
    """GET /api/v1/films/search/?q=&type=multi|movie|tv"""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "tmdb"

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, required=True),
            OpenApiParameter("type", str, required=False, enum=services.SEARCH_TYPES),
        ],
        responses=FilmSearchResultSerializer(many=True),
    )
    def get(self, request):
        query = request.query_params.get("q", "").strip()
        media_type = request.query_params.get("type", "multi")
        if error := services.search_params_error(query, media_type):
            field, message = error
            raise ValidationError({field: message})
        try:
            results = services.search(query, media_type)
        except services.TMDBError:
            # Mensagem genérica: o detalhe do erro não vai para o cliente (#96).
            return Response(
                {"detail": "Erro ao buscar na TMDB."},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(FilmSearchResultSerializer(results, many=True).data)


# Só leitura: sem transação aberta enquanto espera a TMDB (#149).
@method_decorator(transaction.non_atomic_requests, name="dispatch")
class FilmDetailView(APIView):
    """GET /api/v1/films/{media_type}/{tmdb_id}/"""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "tmdb"

    @extend_schema(responses=FilmDetailSerializer)
    def get(self, request, media_type, tmdb_id):
        try:
            film = services.get_detail(media_type, tmdb_id)
        except services.TMDBNotFoundError as exc:
            raise NotFound("Filme/série não encontrado na TMDB.") from exc
        except services.TMDBError as exc:
            raise TMDBUnavailable from exc
        return Response(FilmDetailSerializer(film).data)


# Só leitura: sem transação aberta enquanto espera a TMDB (#149).
@method_decorator(transaction.non_atomic_requests, name="dispatch")
class StreamingView(APIView):
    """GET /api/v1/streaming/{media_type}/{tmdb_id}/"""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "tmdb"

    @extend_schema(responses=StreamingSerializer)
    def get(self, request, media_type, tmdb_id):
        try:
            data = services.get_streaming(media_type, tmdb_id)
        except services.TMDBNotFoundError as exc:
            raise NotFound("Filme/série não encontrado na TMDB.") from exc
        except services.TMDBError as exc:
            raise TMDBUnavailable(
                "Não foi possível consultar os provedores de streaming.",
            ) from exc
        return Response(StreamingSerializer(data).data)


class RankingView(APIView):
    """GET /api/v1/films/rankings/{category}/"""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "tmdb"

    @extend_schema(responses=RankingSerializer)
    def get(self, request, category):
        try:
            data = services.get_ranking(category)
        except ValueError as exc:
            raise NotFound("Categoria de ranking inválida.") from exc
        return Response(RankingSerializer(data).data)
