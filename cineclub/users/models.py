from django.contrib.auth.models import AbstractUser
from django.db.models import CharField
from django.db.models import Q
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils.translation import gettext_lazy as _


class User(AbstractUser):
    """
    Default custom user model for cineclub.
    O cadastro (site e API) fica no app `accounts`: campos novos pedidos no
    cadastro entram em accounts.forms.RegisterForm e
    accounts.serializers.RegisterSerializer.
    """

    # First and last name do not cover name patterns around the globe
    name = CharField(_("Name of User"), blank=True, max_length=255)
    first_name = None  # type: ignore[assignment]
    last_name = None  # type: ignore[assignment]

    class Meta(AbstractUser.Meta):
        constraints = [
            # Login é por e-mail e o site trata username sem diferenciar
            # maiúsculas: duplicatas assim derrubavam o login com 500 (#98).
            UniqueConstraint(
                Lower("email"),
                condition=~Q(email=""),
                name="users_user_email_ci_unique",
                violation_error_message="Esse e-mail já está cadastrado.",
            ),
            UniqueConstraint(
                Lower("username"),
                name="users_user_username_ci_unique",
                violation_error_message="Esse username já está em uso.",
            ),
        ]

    def get_absolute_url(self) -> str:
        """Perfil do usuário no CineClub (/accounts/perfil/<username>/)."""
        return reverse("accounts:profile", kwargs={"username": self.username})
