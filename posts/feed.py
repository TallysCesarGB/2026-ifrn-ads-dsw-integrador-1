"""Queryset do feed, compartilhado pelo site (`posts.views`) e pela API."""

from django.db.models import F
from django.db.models import OuterRef
from django.db.models import Q
from django.db.models import Subquery
from django.db.models.functions import Coalesce
from django.db.models.functions import Greatest

from accounts.models import Follow

from .models import Post
from .models import Recommendation


def feed_queryset(user):
    """Posts de quem o usuário segue e posts que essas pessoas recomendaram
    (#45). Cada post aparece uma vez; se foi recomendado, traz quem foi o
    último a recomendar (`recommended_by_username`) e sobe no feed pela data
    da recomendação (`feed_at`).

    Se o usuário ainda não segue ninguém (ou não há posts), cai para a
    timeline global — igual ao comportamento original do Feed.jsx."""
    following_ids = Follow.objects.filter(follower=user).values("followed_id")
    latest_recommendation = Recommendation.objects.filter(
        original_post=OuterRef("pk"),
        recommended_by_id__in=following_ids,
    ).order_by("-created_at", "-id")

    qs = Post.objects.annotate(
        recommended_by_username=Subquery(
            latest_recommendation.values("recommended_by__username")[:1],
        ),
        recommended_at=Subquery(latest_recommendation.values("created_at")[:1]),
        feed_at=Greatest(
            F("created_at"),
            Coalesce(F("recommended_at"), F("created_at")),
        ),
    )
    feed = qs.filter(
        Q(user_id__in=following_ids)
        # O próprio post recomendado por alguém que eu sigo não volta para mim.
        | (Q(recommended_at__isnull=False) & ~Q(user=user)),
    )
    if not feed.exists():
        feed = qs
    return feed.order_by("-feed_at", "-id")
