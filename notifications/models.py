from django.conf import settings
from django.db import models
from django.urls import reverse


class Notification(models.Model):
    """Aviso para `recipient` sobre algo que `actor` fez.

    Curtida, follow e recomendação são "estados" (dá para desfazer): existe no
    máximo uma notificação por (destinatário, autor, tipo, post), e desfazer a
    ação apaga a notificação. Comentário e resposta no fórum são eventos: cada
    um gera a sua, e some junto com o comentário/mensagem.
    """

    class Kind(models.TextChoices):
        FOLLOW = "follow", "começou a seguir você"
        LIKE = "like", "curtiu sua indicação"
        COMMENT = "comment", "comentou na sua indicação"
        RECOMMEND = "recommend", "recomendou sua indicação"
        FORUM_REPLY = "forum_reply", "respondeu você no fórum"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="destinatário",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="+",
        verbose_name="autor",
    )
    kind = models.CharField("tipo", max_length=20, choices=Kind.choices)
    post = models.ForeignKey(
        "posts.Post",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
    )
    comment = models.ForeignKey(
        "posts.Comment",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
    )
    forum_message = models.ForeignKey(
        "forum.ForumMessage",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField("criada em", auto_now_add=True)
    read_at = models.DateTimeField("lida em", null=True, blank=True)

    class Meta:
        verbose_name = "notificação"
        verbose_name_plural = "notificações"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["recipient", "-created_at", "-id"],
                name="notif_recipient_recent",
            ),
            # Contagem do sino: só as não lidas de cada pessoa.
            models.Index(
                fields=["recipient"],
                condition=models.Q(read_at__isnull=True),
                name="notif_recipient_unread",
            ),
        ]

    def __str__(self):
        return f"@{self.actor} {self.get_kind_display()} (@{self.recipient})"

    def get_absolute_url(self):
        if self.kind == self.Kind.FOLLOW:
            return reverse("accounts:profile", kwargs={"username": self.actor.username})
        msg = self.forum_message
        if self.kind == self.Kind.FORUM_REPLY and msg is not None:
            return f"{msg.get_absolute_url()}#mensagem-{msg.pk}"
        if self.post_id:
            url = reverse("posts:detail", kwargs={"post_id": self.post_id})
            return f"{url}?comentarios=1" if self.kind == self.Kind.COMMENT else url
        return reverse("notifications:list")

    @property
    def is_read(self):
        return self.read_at is not None

    @property
    def text(self):
        return self.get_kind_display()
