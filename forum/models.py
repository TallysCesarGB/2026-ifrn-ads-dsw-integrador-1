from django.conf import settings
from django.db import models
from django.db.models import Count
from django.db.models import F
from django.db.models import OuterRef
from django.db.models import Subquery
from django.db.models.functions import Coalesce
from django.urls import reverse

from posts.models import MEDIA_TYPE_CHOICES

MESSAGE_MAX_LENGTH = 1000


class ForumMessage(models.Model):
    """Mensagem no fórum de um filme/série, aberto a todos os usuários (não só
    a quem se segue). As respostas têm um nível só: `parent` é sempre uma
    mensagem principal."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="forum_messages",
        verbose_name="autor",
    )
    tmdb_id = models.PositiveIntegerField()
    media_type = models.CharField("tipo", max_length=5, choices=MEDIA_TYPE_CHOICES)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="replies",
        blank=True,
        null=True,
        verbose_name="resposta a",
    )
    content = models.TextField("mensagem", max_length=MESSAGE_MAX_LENGTH, blank=True)
    is_removed = models.BooleanField("removida", default=False)
    created_at = models.DateTimeField("criada em", auto_now_add=True)

    class Meta:
        verbose_name = "mensagem do fórum"
        verbose_name_plural = "mensagens do fórum"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["tmdb_id", "media_type", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.user.username}: {self.content[:30]}"

    def get_absolute_url(self):
        return reverse(
            "forum:film",
            kwargs={"media_type": self.media_type, "tmdb_id": self.tmdb_id},
        )

    def remove(self):
        """Exclui a mensagem. Se alguém já respondeu, apaga só o texto, para
        não levar junto as respostas das outras pessoas."""
        if self.replies.exists():
            self.content = ""
            self.is_removed = True
            self.save(update_fields=["content", "is_removed"])
            return
        parent = self.parent
        self.delete()
        # Era a última resposta de uma mensagem já removida: não sobra nada.
        if parent and parent.is_removed and not parent.replies.exists():
            parent.delete()


def annotate_forum_count(post_qs):
    """Anota em cada post quantas mensagens há no fórum do filme, sem um COUNT
    por post (#46)."""
    totals = (
        ForumMessage.objects.filter(
            tmdb_id=OuterRef("tmdb_id"),
            media_type=OuterRef("media_type"),
            is_removed=False,
        )
        .order_by()
        .values(film=F("tmdb_id"))
        .annotate(total=Count("id"))
        .values("total")
    )
    return post_qs.annotate(forum_count=Coalesce(Subquery(totals), 0))
