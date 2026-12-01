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
    If adding fields that need to be filled at user signup,
    check forms.SignupForm and forms.SocialSignupForms accordingly.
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
        """Get URL for user's detail view.

        Returns:
            str: URL for user detail.

        """
        return reverse("users:detail", kwargs={"username": self.username})
