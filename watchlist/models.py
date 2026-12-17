from django.conf import settings
from django.db import models
from django.db.models import Exists
from django.db.models import OuterRef
from django.db.models import Q
from django.utils import timezone

from posts.models import MEDIA_TYPE_CHOICES
from posts.services import confirm_title
from posts.validators import validate_tmdb_image_url


class WatchlistQuerySet(models.QuerySet):
    def pending(self):
        """Na lista, ainda por assistir."""
        return self.filter(watched_at=None)

    def watched(self):
        """Assistidos, do mais recente para o mais antigo."""
        return self.exclude(watched_at=None).order_by("-watched_at", "-id")


class WatchlistItem(models.Model):
    """Filme/série que a pessoa salvou para assistir. Ao marcar como assistido,
    `watched_at` é preenchido: o título sai da lista e entra nos assistidos."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="watchlist",
        verbose_name="usuário",
    )
    tmdb_id = models.PositiveIntegerField()
    media_type = models.CharField("tipo", max_length=5, choices=MEDIA_TYPE_CHOICES)
    title = models.CharField("título", max_length=255)
    poster_url = models.URLField(  # noqa: DJ001
        "pôster",
        blank=True,
        null=True,
        validators=[validate_tmdb_image_url],
    )
    created_at = models.DateTimeField("salvo em", auto_now_add=True)
    watched_at = models.DateTimeField("assistido em", blank=True, null=True)

    objects = WatchlistQuerySet.as_manager()

    class Meta:
        verbose_name = "item da lista"
        verbose_name_plural = "itens das listas"
        ordering = ["-created_at", "-id"]
        constraints = [
            # Só vale para o que está por assistir: quem salva de novo um título
            # já visto mantém o registro anterior nos assistidos.
            models.UniqueConstraint(
                fields=["user", "tmdb_id", "media_type"],
                condition=Q(watched_at=None),
                name="unique_pending_watchlist_item",
            ),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.title}"

    @classmethod
    def toggle(cls, user, media_type, tmdb_id):
        """Salva na lista ou tira dela. Devolve True se ficou salvo. Ao salvar,
        título e pôster vêm da TMDB (pode levantar `TMDBError`)."""
        film = {"user": user, "media_type": media_type, "tmdb_id": tmdb_id}
        deleted, _ = cls.objects.pending().filter(**film).delete()
        if deleted:
            return False
        cls.objects.get_or_create(
            **film,
            watched_at=None,
            defaults=confirm_title(media_type, tmdb_id),
        )
        return True

    def mark_watched(self):
        self.watched_at = timezone.now()
        self.save(update_fields=["watched_at"])

    def back_to_list(self):
        """Desfaz o "assistido". Devolve False se o título já foi salvo de novo."""
        pending = WatchlistItem.objects.pending().filter(
            user_id=self.user_id,
            tmdb_id=self.tmdb_id,
            media_type=self.media_type,
        )
        if pending.exists():
            return False
        self.watched_at = None
        self.save(update_fields=["watched_at"])
        return True


def annotate_is_saved(post_qs, user):
    """Anota em cada post se o título está na lista de `user`, sem consulta por
    post."""
    saved = WatchlistItem.objects.pending().filter(
        user=user,
        tmdb_id=OuterRef("tmdb_id"),
        media_type=OuterRef("media_type"),
    )
    return post_qs.annotate(is_saved=Exists(saved))
