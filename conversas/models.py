"""Conversas privadas (chat) entre duas pessoas.

O modelo já separa conversa e participantes (`ConversationMember`) para dar
lugar a grupos no futuro; hoje toda conversa é direta, com `direct_key`
único ("<menor id>:<maior id>") para não haver duas conversas entre o mesmo
par.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse

from posts.models import MEDIA_TYPE_CHOICES

MESSAGE_MAX_LENGTH = 2000


def direct_key(user_a_id: int, user_b_id: int) -> str:
    low, high = sorted((user_a_id, user_b_id))
    return f"{low}:{high}"


class Conversation(models.Model):
    direct_key = models.CharField(max_length=41, unique=True, null=True, blank=True)
    created_at = models.DateTimeField("criada em", auto_now_add=True)
    # Desnormalizado para a caixa de entrada ordenar e mostrar a prévia sem
    # agregar todas as mensagens.
    last_message = models.ForeignKey(
        "Message",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "conversa"

    def __str__(self):
        return f"Conversa {self.pk}"

    def get_absolute_url(self):
        return reverse("conversas:detail", kwargs={"conversation_id": self.pk})


class ConversationMember(models.Model):
    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="members",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversation_memberships",
    )
    # Ids de mensagem crescem: "li até a 120" basta para contar as não lidas.
    last_read_message_id = models.PositiveBigIntegerField(default=0)
    # "Apagar conversa" (só para mim): esconde da caixa de entrada e o
    # histórico anterior; uma mensagem nova faz a conversa voltar.
    cleared_before_id = models.PositiveBigIntegerField(default=0)
    hidden = models.BooleanField(default=False)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "participante"
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "user"],
                name="unique_conversation_member",
            ),
        ]
        indexes = [models.Index(fields=["user", "hidden"])]

    def __str__(self):
        return f"@{self.user} em {self.conversation}"


class Message(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text", "Texto"
        RECOMMENDATION = "recommendation", "Indicação de filme/série"
        POST = "post", "Indicação compartilhada"

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_messages",
    )
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.TEXT)
    content = models.TextField(max_length=MESSAGE_MAX_LENGTH, blank=True)
    # Cópia do título no momento do envio (a mensagem não muda se a TMDB ou
    # o post mudarem; se o post for apagado, o filme continua aparecendo).
    tmdb_id = models.PositiveIntegerField(null=True, blank=True)
    media_type = models.CharField(max_length=5, choices=MEDIA_TYPE_CHOICES, blank=True)
    title = models.CharField(max_length=255, blank=True)
    poster_url = models.URLField(max_length=500, null=True, blank=True)  # noqa: DJ001
    post = models.ForeignKey(
        "posts.Post",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    # Gerado pelo cliente: reenviar a mesma mensagem (rede caiu antes da
    # resposta) não duplica.
    client_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "mensagem"
        verbose_name_plural = "mensagens"
        ordering = ["id"]
        indexes = [models.Index(fields=["conversation", "id"])]
        constraints = [
            models.UniqueConstraint(
                fields=["sender", "client_id"],
                condition=models.Q(client_id__isnull=False),
                name="unique_message_client_id",
            ),
        ]

    def __str__(self):
        return f"@{self.sender}: {self.preview}"

    @property
    def is_removed(self):
        return self.removed_at is not None

    @property
    def has_film(self):
        return self.tmdb_id is not None

    @property
    def film_url(self):
        if not self.has_film:
            return None
        return reverse(
            "films:detail",
            kwargs={"media_type": self.media_type, "tmdb_id": self.tmdb_id},
        )

    @property
    def preview(self):
        """Texto curto para a caixa de entrada e as notificações."""
        if self.is_removed:
            return "Mensagem apagada"
        if self.has_film and not self.content:
            return f"Indicou “{self.title}”"
        if self.has_film:
            return f"“{self.title}”: {self.content[:80]}"
        return self.content[:100]
