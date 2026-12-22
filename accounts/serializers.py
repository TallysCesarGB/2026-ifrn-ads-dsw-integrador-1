from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .forms import normalize_code
from .models import Profile

User = get_user_model()


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = ["display_name", "bio", "avatar"]


class UserSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(
        source="profile.display_name_or_username",
        read_only=True,
    )
    bio = serializers.CharField(source="profile.bio", read_only=True)
    avatar_url = serializers.CharField(source="profile.avatar_url", read_only=True)
    followers_count = serializers.IntegerField(
        source="profile.followers_count",
        read_only=True,
    )
    following_count = serializers.IntegerField(
        source="profile.following_count",
        read_only=True,
    )
    posts_count = serializers.IntegerField(source="profile.posts_count", read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "display_name",
            "bio",
            "avatar_url",
            "followers_count",
            "following_count",
            "posts_count",
            "date_joined",
        ]
        read_only_fields = fields


class PublicUserSerializer(UserSerializer):
    """Perfil público: os mesmos dados do UserSerializer, sem o e-mail."""

    class Meta(UserSerializer.Meta):
        fields = [
            "id",
            "username",
            "display_name",
            "bio",
            "avatar_url",
            "followers_count",
            "following_count",
            "posts_count",
            "date_joined",
        ]
        read_only_fields = fields


class RegisterSerializer(serializers.ModelSerializer):
    # O e-mail é opcional no model, mas é o login do CineClub: aqui é obrigatório.
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, validators=[validate_password])
    display_name = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
    )

    class Meta:
        model = User
        fields = ["username", "email", "password", "display_name"]

    def validate_username(self, value):
        # Mesmas regras do RegisterForm do site: sem diferenciar maiúsculas.
        username = value.lstrip("@").strip()
        if User.objects.filter(username__iexact=username).exists():
            raise serializers.ValidationError("Esse username já está em uso.")
        return username

    def validate_email(self, value):
        email = value.strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Esse e-mail já está cadastrado.")
        return email

    def create(self, validated_data):
        display_name = validated_data.pop("display_name", "")
        user = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=validated_data["password"],
            is_active=False,
            awaiting_activation=True,
        )
        user.profile.display_name = display_name or user.username
        user.profile.save()
        return user


class FollowActionSerializer(serializers.Serializer):
    following = serializers.BooleanField(read_only=True)
    followers_count = serializers.IntegerField(read_only=True)


class ProfileUpdateSerializer(serializers.Serializer):
    """Corpo do `PATCH /api/v1/auth/me/` (só documentação: a validação é a do
    `ProfileEditForm`, a mesma do site, com o processamento do avatar do
    #106). Todos os campos são opcionais; `avatar` vazio ou nulo remove a
    foto (#151)."""

    display_name = serializers.CharField(required=False, allow_blank=True)
    bio = serializers.CharField(required=False, allow_blank=True)
    avatar = serializers.ImageField(required=False, allow_null=True)


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Senha atual incorreta.")
        return value

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


class DeleteAccountSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Senha incorreta.")
        return value


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()


class CodeSerializer(EmailSerializer):
    code = serializers.CharField(max_length=20)

    def validate_code(self, value):
        return normalize_code(value)


class PasswordResetConfirmSerializer(CodeSerializer):
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)
