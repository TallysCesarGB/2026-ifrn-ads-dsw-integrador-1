import re
from typing import cast

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from .avatars import AVATAR_MAX_BYTES
from .avatars import process_avatar
from .models import Profile
from .models import username_for_email_login

User = get_user_model()
USERNAME_MAX_LENGTH = cast(
    "int",
    User._meta.get_field("username").max_length,  # noqa: SLF001 -- API pública do Django
)


def normalize_code(value) -> str:
    return re.sub(r"[\s-]", "", str(value))


class RegisterForm(forms.Form):
    """Formulário de cadastro — equivalente ao POST /auth/register original."""

    display_name = forms.CharField(
        label="Nome de exibição",
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Seu nome"}),
    )
    username = forms.CharField(
        label="Username",
        max_length=USERNAME_MAX_LENGTH + 1,  # +1 para o "@" opcional na frente
        widget=forms.TextInput(attrs={"placeholder": "@seunome"}),
    )
    email = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"placeholder": "seu@email.com"}),
    )
    password = forms.CharField(
        label="Senha",
        widget=forms.PasswordInput(attrs={"placeholder": "••••••••"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].lstrip("@").strip()
        # Mesmas regras do model (e da API): só letras, números e . @ + - _,
        # sem HTML, "/" ou espaços, que quebram o feed e abrem XSS (#97).
        if not username:
            raise ValidationError("Informe um username.")
        if len(username) > USERNAME_MAX_LENGTH:
            raise ValidationError(
                f"O username pode ter no máximo {USERNAME_MAX_LENGTH} caracteres.",
            )
        User.username_validator(username)
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("Esse username já está em uso.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("Esse e-mail já está cadastrado.")
        return email

    def clean_password(self):
        """Aplica as mesmas regras de senha da API (AUTH_PASSWORD_VALIDATORS):
        mínimo de 8 caracteres, não pode ser comum, só números ou parecida
        com o username/e-mail."""
        password = self.cleaned_data["password"]
        candidate = User(
            username=self.cleaned_data.get("username", ""),
            email=self.cleaned_data.get("email", ""),
        )
        validate_password(password, user=candidate)
        return password

    def save(self):
        data = self.cleaned_data
        user = User.objects.create_user(
            username=data["username"],
            email=data["email"],
            password=data["password"],
            is_active=False,
            awaiting_activation=True,
        )
        profile = user.profile
        profile.display_name = data.get("display_name") or data["username"]
        profile.save()
        return user


class LoginForm(AuthenticationForm):
    """Login por e-mail + senha (o projeto original autentica por e-mail)."""

    username = forms.EmailField(
        label="E-mail",
        widget=forms.EmailInput(attrs={"placeholder": "seu@email.com"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].widget.attrs["placeholder"] = "••••••••"

    def clean(self):
        email = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        if email and password:
            username = username_for_email_login(email, password)
            if username is None:
                raise ValidationError("Credenciais inválidas.")
            self.cleaned_data["username"] = username
        return super().clean()


class ProfileEditForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["display_name", "bio", "avatar"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3, "maxlength": 280}),
            "avatar": forms.ClearableFileInput(
                attrs={
                    "accept": "image/jpeg,image/png,image/webp,image/gif",
                    "data-max-bytes": AVATAR_MAX_BYTES,
                },
            ),
        }

    def clean_avatar(self):
        """Foto nova: limita tamanho/dimensões e converte para WebP (#106).
        Sem upload novo (ou ao remover), devolve o valor como veio."""
        avatar = self.cleaned_data.get("avatar")
        if isinstance(avatar, UploadedFile):
            return process_avatar(avatar)
        return avatar


class StyledPasswordChangeForm(PasswordChangeForm):
    """Troca de senha logado, com os placeholders do projeto (#151)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.fields:
            self.fields[name].widget.attrs["placeholder"] = "••••••••"


class PasswordResetRequestForm(forms.Form):
    email = forms.EmailField(
        label="E-mail",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"placeholder": "seu@email.com", "autocomplete": "email"},
        ),
    )


class CodeForm(forms.Form):
    """Código de seis dígitos. Aceita espaço e traço, comuns ao colar."""

    code = forms.CharField(
        label="Código",
        max_length=20,
        widget=forms.TextInput(
            attrs={
                "class": "code-input",
                "placeholder": "000000",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "autofocus": True,
            },
        ),
    )

    def clean_code(self):
        return normalize_code(self.cleaned_data["code"])


class StyledSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.fields:
            self.fields[name].widget.attrs["placeholder"] = "••••••••"


class DeleteAccountForm(forms.Form):
    """Excluir a conta exige a senha atual (#151)."""

    password = forms.CharField(
        label="Sua senha",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"placeholder": "••••••••", "autocomplete": "current-password"},
        ),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Senha incorreta.")
        return password


class MessagePrivacyForm(forms.ModelForm):
    """Quem pode começar uma conversa privada comigo (chat)."""

    class Meta:
        model = Profile
        fields = ["message_privacy"]
        widgets = {"message_privacy": forms.RadioSelect}
