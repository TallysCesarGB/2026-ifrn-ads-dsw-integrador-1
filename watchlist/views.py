from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_POST

from accounts.throttling import rate_limited
from films import services as tmdb

from .models import WatchlistItem

WATCHLIST_PAGE_SIZE = 20


def _render_tab(request, items, active_tab):
    page_obj = Paginator(items, WATCHLIST_PAGE_SIZE).get_page(
        request.GET.get("page", 1),
    )
    return render(
        request,
        "watchlist/watchlist.html",
        {"page_obj": page_obj, "active_tab": active_tab},
    )


@login_required
@require_GET
def watchlist(request):
    """Minha lista: o que falta assistir."""
    return _render_tab(request, request.user.watchlist.pending(), "lista")


@login_required
@require_GET
def watched(request):
    """Assistidos, do mais recente para o mais antigo."""
    return _render_tab(request, request.user.watchlist.watched(), "assistidos")


@login_required
@require_POST
@rate_limited("actions")
def toggle_saved(request, media_type, tmdb_id):
    """Botão de salvar (AJAX), no feed e na página do filme."""
    try:
        saved = WatchlistItem.toggle(request.user, media_type, tmdb_id)
    except tmdb.TMDBNotFoundError:
        return JsonResponse({"error": "Filme/série não encontrado."}, status=404)
    except tmdb.TMDBError:
        return JsonResponse(
            {"error": "Não foi possível confirmar o filme/série na TMDB."},
            status=502,
        )
    return JsonResponse({"saved": saved})


@login_required
@require_POST
def mark_watched(request, item_id):
    """Check da lista: o título sai dela e entra nos assistidos."""
    item = get_object_or_404(request.user.watchlist.pending(), id=item_id)
    item.mark_watched()
    messages.success(request, f'"{item.title}" foi para os assistidos.')
    return redirect("watchlist:list")


@login_required
@require_POST
def back_to_list(request, item_id):
    """Desfaz o check: o título volta dos assistidos para a lista."""
    item = get_object_or_404(request.user.watchlist.watched(), id=item_id)
    if item.back_to_list():
        messages.success(request, f'"{item.title}" voltou para a sua lista.')
    else:
        messages.info(request, f'"{item.title}" já está na sua lista.')
    return redirect("watchlist:watched_list")
