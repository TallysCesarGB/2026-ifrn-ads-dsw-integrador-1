from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from accounts.throttling import rate_limited
from ratings.models import MAX_SCORE
from ratings.models import MIN_SCORE
from ratings.models import Rating

from . import services


# Só leitura: sem transação aberta enquanto espera a TMDB (#149).
@transaction.non_atomic_requests
@login_required
def film_detail(request, media_type, tmdb_id):
    """Página de detalhes do filme/série — equivalente à FilmDetail.jsx."""
    try:
        film = services.get_detail(media_type, tmdb_id)
    except services.TMDBNotFoundError as exc:
        raise Http404("Filme/série não encontrado na TMDB.") from exc
    except services.TMDBError:
        # Falha de rede, timeout ou 5xx: o título pode existir. Responde 503
        # (temporário) para clientes e crawlers não tratarem a URL como
        # inexistente (#147).
        return render(request, "films/tmdb_unavailable.html", status=503)

    average, total = Rating.average_for(tmdb_id, film["media_type"])
    my_score = (
        Rating.objects.filter(
            user=request.user,
            tmdb_id=tmdb_id,
            media_type=film["media_type"],
        )
        .values_list("score", flat=True)
        .first()
    )

    return render(
        request,
        "films/film_detail.html",
        {
            "film": film,
            "rating_average": average,
            "rating_total": total,
            "my_score": my_score,
            "is_saved": request.user.watchlist.pending()
            .filter(tmdb_id=tmdb_id, media_type=film["media_type"])
            .exists(),
            "score_range": range(MIN_SCORE, MAX_SCORE + 1),
        },
    )


@login_required
@require_GET
@rate_limited("tmdb", methods=("GET",))
def search_json(request):
    """Endpoint AJAX usado pela página 'Nova indicação' para buscar na TMDB."""
    query = request.GET.get("q", "").strip()
    media_type = request.GET.get("type", "multi")
    if error := services.search_params_error(query, media_type):
        field, message = error
        if field == "q" and len(query) < services.MIN_QUERY_LENGTH:
            # A página ainda está digitando: sem resultados, sem erro.
            return JsonResponse([], safe=False)
        return JsonResponse({"error": message}, status=400)
    try:
        results = services.search(query, media_type)
    except services.TMDBError:
        return JsonResponse({"error": "Erro ao buscar na TMDB."}, status=502)
    return JsonResponse(results, safe=False)


@login_required
@require_GET
@rate_limited("tmdb", methods=("GET",))
def rankings_json(request, category):
    """Endpoint AJAX usado pelos Stories no topo do feed."""
    try:
        data = services.get_ranking(category)
    except ValueError:
        return JsonResponse({"error": "Categoria inválida."}, status=404)
    return JsonResponse(data)
