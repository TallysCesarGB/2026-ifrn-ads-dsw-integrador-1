from django.conf import settings
from django.db import models
from django.db import transaction
from django.db.models import Count
from django.db.models import Q
from django.urls import reverse

from .avatars import initials_avatar


def annotate_profile_counts(user_qs):
    """Anota posts/seguidores/seguindo num queryset de usuários, evitando um
    COUNT por usuário nas listagens (#46). Lidos pelas properties do Profile."""
    return user_qs.annotate(
        num_posts=Count("posts", distinct=True),
        num_followers=Count("followers_set", distinct=True),
        num_following=Count("following_set", distinct=True),
    )


def username_for_email_login(email, password):
    """Username da conta que faz login com esse e-mail, ou None (#98).

    O e-mail é único no banco (sem diferenciar maiúsculas), mas o login não
    usa `.get()`: se sobrar alguma duplicata, um `MultipleObjectsReturned`
    derrubaria o login com 500. Havendo mais de uma conta, vale a que tem
    essa senha; assim ninguém trava o login de outra pessoa.
    """
    from django.contrib.auth import get_user_model  # noqa: PLC0415

    users = list(
        get_user_model().objects.filter(email__iexact=email).order_by("pk"),
    )
    if not users:
        # Calcula um hash à toa: sem isso, e-mail inexistente responderia
        # mais rápido que senha errada, e o tempo revelaria quem tem conta
        # (#152). É o mesmo truque do `ModelBackend` do Django.
        get_user_model()().set_password(password)
        return None
    if len(users) > 1:
        for user in users:
            if user.check_password(password):
                return user.username
    return users[0].username


def avatar_upload_to(instance, filename):
    # O nome já vem gerado (`<uuid>.webp`) por accounts.avatars (#106).
    return f"avatars/{instance.user_id}/{filename}"


def delete_avatar_file(storage, name):
    """Apaga o arquivo de avatar depois do commit, para não perder a foto se
    a transação for desfeita (#106)."""
    if name:
        transaction.on_commit(lambda: storage.delete(name))


class Profile(models.Model):
    """Dados adicionais do usuário (equivalente aos campos extras da
    tabela `users` do projeto original: display_name, bio, avatar)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )

    class MessagePrivacy(models.TextChoices):
        EVERYONE = "everyone", "Qualquer pessoa"
        FOLLOWING = "following", "Só pessoas que eu sigo"
        NOBODY = "nobody", "Ninguém"

    display_name = models.CharField(max_length=120, blank=True)
    bio = models.TextField(max_length=280, blank=True)
    avatar = models.ImageField(upload_to=avatar_upload_to, blank=True, null=True)
    # Quem pode começar uma conversa privada com esta pessoa. Padrão aberto,
    # como nas redes sociais: quem quiser restringe aqui, e o bloqueio corta
    # tudo. Com "só quem eu sigo" de padrão, ninguém achava ninguém.
    message_privacy = models.CharField(
        "quem pode me enviar mensagens",
        max_length=10,
        choices=MessagePrivacy.choices,
        default=MessagePrivacy.EVERYONE,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.user.username

    def save(self, *args, **kwargs):
        """Ao trocar ou remover o avatar, apaga o arquivo anterior (#106)."""
        old_name = None
        if self.pk:
            old_name = (
                Profile.objects.filter(pk=self.pk)
                .values_list("avatar", flat=True)
                .first()
            )
        super().save(*args, **kwargs)
        if old_name and old_name != self.avatar.name:
            delete_avatar_file(self.avatar.storage, old_name)

    def get_absolute_url(self):
        return reverse("accounts:profile", kwargs={"username": self.user.username})

    @property
    def display_name_or_username(self):
        return self.display_name or self.user.username

    @property
    def avatar_url(self):
        if self.avatar:
            return self.avatar.url
        # Iniciais geradas localmente, sem serviço externo (#152).
        return initials_avatar(self.display_name_or_username, seed=self.user.username)

    def _user_annotation(self, name):
        """Valor anotado por `annotate_profile_counts`, se o usuário já estiver
        carregado (ex.: via select_related("profile")); senão None."""
        if Profile.user.is_cached(self):
            return getattr(self.user, name, None)
        return None

    @property
    def followers_count(self):
        annotated = self._user_annotation("num_followers")
        if annotated is not None:
            return annotated
        return Follow.objects.filter(followed_id=self.user_id).count()

    @property
    def following_count(self):
        annotated = self._user_annotation("num_following")
        if annotated is not None:
            return annotated
        return Follow.objects.filter(follower_id=self.user_id).count()

    @property
    def posts_count(self):
        annotated = self._user_annotation("num_posts")
        if annotated is not None:
            return annotated
        from posts.models import Post  # noqa: PLC0415

        return Post.objects.filter(user_id=self.user_id).count()


class Follow(models.Model):
    """Relação de "seguir" entre dois usuários."""

    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following_set",
    )
    followed = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="followers_set",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "followed"],
                name="unique_follow",
            ),
            models.CheckConstraint(
                condition=~Q(follower=models.F("followed")),
                name="cannot_follow_self",
            ),
        ]
        indexes = [
            models.Index(fields=["follower"]),
            models.Index(fields=["followed"]),
        ]

    def __str__(self):
        return f"{self.follower} → {self.followed}"


class BlockQuerySet(models.QuerySet):
    def between(self, user_a_id, user_b_id):
        """Se um dos dois bloqueou o outro (em qualquer direção)."""
        return self.filter(
            Q(blocker_id=user_a_id, blocked_id=user_b_id)
            | Q(blocker_id=user_b_id, blocked_id=user_a_id),
        ).exists()


class Block(models.Model):
    """`blocker` bloqueou `blocked`: nenhum dos dois manda mensagem ao outro,
    nem segue, nem recebe notificações das ações do outro."""

    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_made",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_received",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = BlockQuerySet.as_manager()

    class Meta:
        verbose_name = "bloqueio"
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block"),
            models.CheckConstraint(
                condition=~Q(blocker=models.F("blocked")),
                name="cannot_block_self",
            ),
        ]

    def __str__(self):
        return f"{self.blocker} bloqueou {self.blocked}"


class EmailCode(models.Model):
    """Código enviado por e-mail. As regras de uso estão em accounts.codes."""

    class Purpose(models.TextChoices):
        ACTIVATION = "activation", "Ativar a conta"
        PASSWORD_RESET = "password_reset", "Recuperar a senha"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_codes",
    )
    purpose = models.CharField(max_length=20, choices=Purpose)
    code_hash = models.CharField(max_length=64)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "código por e-mail"
        verbose_name_plural = "códigos por e-mail"
        indexes = [
            models.Index(fields=["user", "purpose", "-id"], name="email_code_latest"),
        ]

    def __str__(self):
        return f"{self.get_purpose_display()} ({self.user_id})"
