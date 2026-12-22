from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Exists
from django.db.models import OuterRef
from django.http import Http404
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.shortcuts import redirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET
from django.views.decorators.http import require_POST

from accounts.throttling import rate_limited
from forum.models import annotate_forum_count
from ratings.models import Rating
from watchlist.models import annotate_is_saved

from .feed import feed_queryset
from .forms import CommentForm
from .forms import NewPostForm
from .models import Comment
from .models import Like
from .models import Post
from .models import Recommendation


def _annotate_posts(qs, user):
    liked_subquery = Like.objects.filter(post=OuterRef("pk"), user=user)
    recommended_subquery = Recommendation.objects.filter(
        original_post=OuterRef("pk"),
        recommended_by=user,
    )
    qs = annotate_is_saved(qs, user)
    return annotate_forum_count(
        qs.select_related("user", "user__profile")
        .with_counts()
        .annotate(
            is_liked=Exists(liked_subquery),
            is_recommended=Exists(recommended_subquery),
        ),
    )


@login_required
def feed(request):
    qs = _annotate_posts(feed_queryset(request.user), request.user)
    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    return render(
        request,
        "posts/feed.html",
        {"page_obj": page_obj, "posts": page_obj.object_list},
    )


@login_required
def post_detail(request, post_id):
    """Uma indicação só, com o mesmo card do feed. Destino das notificações
    e das indicações compartilhadas no chat."""
    posts = list(_annotate_posts(Post.objects.filter(pk=post_id), request.user))
    if not posts:
        msg = "Indicação não encontrada."
        raise Http404(msg)
    return render(
        request,
        "posts/detail.html",
        {
            "posts": posts,
            "post": posts[0],
            "open_comments": "comentarios" in request.GET,
        },
    )


@login_required
@require_GET
def feed_more(request):
    """Paginação via AJAX (botão "Ver mais")."""
    qs = _annotate_posts(feed_queryset(request.user), request.user)
    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    html = render_to_string(
        "posts/_post_list.html",
        {"posts": page_obj.object_list},
        request=request,
    )
    return JsonResponse({"html": html, "has_next": page_obj.has_next()})


@login_required
@rate_limited("content", ajax=False)
def new_post(request):
    form = NewPostForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            post = form.save(user=request.user)
            messages.success(request, f'Indicação de "{post.title}" publicada!')
            return redirect("posts:feed")
        errors = form.non_field_errors() or form.errors.get("comment")
        messages.error(
            request,
            str(errors[0]) if errors else "Selecione um filme/série antes de publicar.",
        )
    return render(request, "posts/new_post.html", {"form": form})


@login_required
@require_POST
@rate_limited("actions")
def toggle_like(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    like, created = Like.objects.get_or_create(user=request.user, post=post)
    if not created:
        like.delete()
        liked = False
    else:
        liked = True
    return JsonResponse({"liked": liked, "likes_count": post.likes_count})


@login_required
@require_POST
@rate_limited("actions")
def recommend_post(request, post_id):
    """Recomenda/desfaz (toggle) a indicação de outra pessoa (#45)."""
    post = get_object_or_404(Post, id=post_id)
    if post.user_id == request.user.id:
        return JsonResponse(
            {"detail": "Não é possível recomendar a própria indicação."},
            status=400,
        )
    recommended = Recommendation.toggle(post, request.user)
    return JsonResponse(
        {
            "recommended": recommended,
            "recommendations_count": post.recommendations_count,
        },
    )


@login_required
@require_GET
def list_comments(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    comments = post.comment_set.select_related("user", "user__profile")
    my_rating = dict(
        Rating.objects.filter(
            tmdb_id=post.tmdb_id,
            media_type=post.media_type,
        ).values_list(
            "user_id",
            "score",
        ),
    )
    data = [
        {
            "id": c.id,
            "username": c.user.username,
            "avatar_url": c.user.profile.avatar_url,
            "content": c.content,
            "movie_rating": my_rating.get(c.user_id),
            "can_delete": can_delete_comment(request.user, c),
            "created_at": c.created_at.isoformat(),
        }
        for c in comments
    ]
    return JsonResponse(data, safe=False)


@login_required
@require_POST
@rate_limited("content")
def create_comment(request, post_id):
    post = get_object_or_404(Post, id=post_id)
    form = CommentForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"errors": form.errors}, status=400)
    comment = form.save(commit=False)
    comment.post = post
    comment.user = request.user
    comment.save()
    return JsonResponse(
        {
            "id": comment.id,
            "username": comment.user.username,
            "avatar_url": comment.user.profile.avatar_url,
            "content": comment.content,
            "created_at": comment.created_at.isoformat(),
            "can_delete": True,
        },
        status=201,
    )


def can_delete_comment(user, comment):
    """Quem escreveu o comentário ou o dono do post em que ele está (#47)."""
    return user.id in (comment.user_id, comment.post.user_id)


def _wants_json(request):
    return "application/json" in request.headers.get("Accept", "")


@login_required
@require_POST
def delete_post(request, post_id):
    """Exclui a própria indicação (#47). Responde JSON para o feed (AJAX) e
    redireciona com mensagem quando vem de um <form> comum."""
    post = get_object_or_404(Post, id=post_id)
    if post.user_id != request.user.id:
        if _wants_json(request):
            return JsonResponse({"detail": "Sem permissão."}, status=403)
        raise PermissionDenied
    title = post.title
    post.delete()
    if _wants_json(request):
        return JsonResponse({"ok": True})
    messages.success(request, f'Indicação de "{title}" excluída.')
    return redirect("posts:feed")


@login_required
@require_POST
def delete_comment(request, comment_id):
    """Exclui um comentário: do próprio autor ou do dono do post (#47)."""
    comment = get_object_or_404(Comment.objects.select_related("post"), id=comment_id)
    if not can_delete_comment(request.user, comment):
        return JsonResponse({"detail": "Sem permissão."}, status=403)
    post = comment.post
    comment.delete()
    return JsonResponse({"ok": True, "comments_count": post.comments_count})
