from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.views.decorators.http import require_POST

from accounts.throttling import rate_limited
from films import services as tmdb
from posts.models import Post

from .forms import ForumMessageForm
from .models import ForumMessage

# Mensagens principais por página; as respostas acompanham a mensagem.
FORUM_PAGE_SIZE = 20


def _film_or_404(media_type, tmdb_id):
    """Título e pôster do filme. Com a TMDB fora do ar, usa os dados de uma
    indicação já publicada, para o fórum continuar abrindo."""
    try:
        return tmdb.get_detail(media_type, tmdb_id)
    except tmdb.TMDBNotFoundError as exc:
        msg = "Filme/série não encontrado na TMDB."
        raise Http404(msg) from exc
    except tmdb.TMDBError as exc:
        post = Post.objects.filter(media_type=media_type, tmdb_id=tmdb_id).first()
        if post is None:
            msg = "Não foi possível confirmar o filme/série na TMDB."
            raise Http404(msg) from exc
        return {
            "tmdb_id": tmdb_id,
            "media_type": media_type,
            "title": post.title,
            "poster_url": post.poster_url,
        }


@login_required
@rate_limited("content", ajax=False)
def forum(request, media_type, tmdb_id):
    """Fórum de um filme/série: GET lista, POST publica mensagem ou resposta."""
    film = _film_or_404(media_type, tmdb_id)
    film_messages = ForumMessage.objects.filter(media_type=media_type, tmdb_id=tmdb_id)
    topics = film_messages.filter(parent=None)
    form = ForumMessageForm(request.POST or None)

    if request.method == "POST":
        if form.is_valid():
            parent = None
            if form.cleaned_data["parent"]:
                # Só mensagens principais deste mesmo fórum podem ser respondidas.
                parent = get_object_or_404(
                    topics,
                    id=form.cleaned_data["parent"],
                    is_removed=False,
                )
            message = ForumMessage.objects.create(
                user=request.user,
                media_type=media_type,
                tmdb_id=tmdb_id,
                parent=parent,
                content=form.cleaned_data["content"],
            )
            # Volta para a página em que a resposta foi escrita.
            page = request.GET.get("page", "") if parent else ""
            query = f"?page={page}" if page.isdecimal() else ""
            return redirect(
                f"{message.get_absolute_url()}{query}#mensagem-{message.id}",
            )
        messages.error(request, str(next(iter(form.errors.values()))[0]))

    replies = ForumMessage.objects.select_related("user__profile").order_by(
        "created_at",
        "id",
    )
    page_obj = Paginator(
        topics.select_related("user__profile").prefetch_related(
            Prefetch("replies", queryset=replies),
        ),
        FORUM_PAGE_SIZE,
    ).get_page(request.GET.get("page", 1))
    return render(
        request,
        "forum/forum.html",
        {
            "film": film,
            "media_type": media_type,
            "tmdb_id": tmdb_id,
            "form": form,
            "page_obj": page_obj,
            "total": film_messages.filter(is_removed=False).count(),
        },
    )


@login_required
@require_POST
def delete_message(request, message_id):
    """Exclui a própria mensagem do fórum."""
    message = get_object_or_404(ForumMessage, id=message_id, is_removed=False)
    if message.user_id != request.user.id:
        raise PermissionDenied
    url = message.get_absolute_url()
    message.remove()
    messages.success(request, "Mensagem excluída.")
    return redirect(url)
