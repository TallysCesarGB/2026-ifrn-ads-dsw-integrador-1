from django.conf import settings
from django.db import models
from django.db.models import Count
from django.db.models import IntegerField
from django.db.models import OuterRef
from django.db.models import Subquery
from django.db.models.functions import Coalesce
from django.urls import reverse

from .validators import validate_tmdb_image_url

MEDIA_TYPE_CHOICES = [("movie", "Filme"), ("tv", "Série")]
# Limite do texto da indicação, que vai inteiro para o feed (#103)
POST_COMMENT_MAX_LENGTH = 1000


class PostQuerySet(models.QuerySet):
    def with_counts(self):
        """Anota curtidas, comentários e recomendações numa única query,
        evitando um COUNT por post nas listagens (#46). Lidos por
        `likes_count`, `comments_count` e `recommendations_count`.

        Cada total é uma subquery correlacionada, e não `Count()` sobre as
        relações: três `LEFT JOIN` multiplicariam as linhas de cada post
        (curtidas x comentários x recomendações) antes do `GROUP BY` (#155)."""
        return self.annotate(
            num_likes=_count_by_post(Like, "post"),
            num_comments=_count_by_post(Comment, "post"),
            num_recommendations=_count_by_post(Recommendation, "original_post"),
        )


def _count_by_post(model, post_field):
    """Subquery com o total de linhas de `model` que apontam para o post."""
    totals = (
        model.objects.filter(**{post_field: OuterRef("pk")})
        .order_by()
        .values(post_field)
        .annotate(total=Count("*"))
        .values("total")
    )
    return Coalesce(Subquery(totals, output_field=IntegerField()), 0)


class Post(models.Model):
    """Indicação de filme/série feita por um usuário."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="posts",
    )
    tmdb_id = models.PositiveIntegerField()
    media_type = models.CharField(
        max_length=5,
        choices=MEDIA_TYPE_CHOICES,
        default="movie",
    )
    title = models.CharField(max_length=255)
    poster_url = models.URLField(  # noqa: DJ001
        blank=True,
        null=True,
        validators=[validate_tmdb_image_url],
    )
    comment = models.TextField(blank=True, max_length=POST_COMMENT_MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = PostQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["tmdb_id", "media_type"]),
            models.Index(fields=["-created_at"]),
        ]

    def __str__(self):
        return f"{self.user.username} → {self.title}"

    def get_absolute_url(self):
        return reverse(
            "films:detail",
            kwargs={"media_type": self.media_type, "tmdb_id": self.tmdb_id},
        )

    @property
    def likes_count(self):
        if hasattr(self, "num_likes"):
            return self.num_likes
        return self.likes.count()

    @property
    def comments_count(self):
        if hasattr(self, "num_comments"):
            return self.num_comments
        return self.comment_set.count()

    @property
    def recommendations_count(self):
        if hasattr(self, "num_recommendations"):
            return self.num_recommendations
        return self.recommendations.count()


class Like(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="likes",
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="likes")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_like"),
        ]

    def __str__(self):
        return f"{self.user.username} curtiu #{self.post_id}"


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comment_set")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    content = models.TextField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.user.username}: {self.content[:30]}"


class Recommendation(models.Model):
    """Registro de "recomendar/repostar" a indicação de outra pessoa
    (equivalente ao evento `post.recomendado` do projeto original)."""

    original_post = models.ForeignKey(
        Post,
        on_delete=models.CASCADE,
        related_name="recommendations",
    )
    recommended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recommendations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Uma recomendação por pessoa e post: o botão é um toggle (#45).
            models.UniqueConstraint(
                fields=["original_post", "recommended_by"],
                name="unique_recommendation",
            ),
        ]

    def __str__(self):
        return f"{self.recommended_by.username} recomendou #{self.original_post_id}"

    @classmethod
    def toggle(cls, post, user):
        """Recomenda o post ou desfaz a recomendação. Devolve True se ficou
        recomendado. Quem chama deve barrar o próprio post antes."""
        recommendation, created = cls.objects.get_or_create(
            original_post=post,
            recommended_by=user,
        )
        if not created:
            recommendation.delete()
        return created
