from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import Profile
from .models import username_for_email_login

User = get_user_model()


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
        max_length=150,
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
        }
