from typing import cast

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils.datastructures import MultiValueDict
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework import permissions
from rest_framework import serializers
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import Throttled
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenBlacklistView
from rest_framework_simplejwt.views import TokenObtainPairView

from audit.models import Action
from audit.models import AuditEvent
from audit.selectors import ActivitySerializer
from audit.selectors import activity_for
from audit.services import record

from . import codes
from .activation import ACTIVATION
from .activation import PASSWORD_RESET
from .activation import account_for_reset
from .activation import activate
from .activation import discard_expired_accounts
from .activation import finish_password_reset
from .activation import pending_account
from .activation import request_password_reset
from .blocking import block_user
from .blocking import is_blocked
from .blocking import unblock_user
from .forms import ProfileEditForm
from .models import Follow
from .models import Profile
from .models import annotate_profile_counts
from .models import username_for_email_login
from .serializers import CodeSerializer
from .serializers import DeleteAccountSerializer
from .serializers import DetailSerializer
from .serializers import EmailSerializer
from .serializers import FollowActionSerializer
from .serializers import PasswordChangeSerializer
from .serializers import PasswordResetConfirmSerializer
from .serializers import ProfileUpdateSerializer
from .serializers import PublicUserSerializer
from .serializers import RegisterSerializer
from .serializers import UserSerializer
from .throttling import LOCKOUT_MESSAGE
from .throttling import clear_login_failures
from .throttling import login_locked
from .throttling import register_login_failure
from .tokens import revoke_refresh_tokens

User = get_user_model()

MIN_SEARCH_LENGTH = 2

NOT_ACTIVATED = "Confirme seu e-mail com o código que enviamos para ativar a conta."
CODE_REFUSED = "Código incorreto ou vencido."
CODE_SENT = "Se houver uma conta com esse e-mail, o código foi enviado."


class EmailTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Permite login via e-mail + senha (compatível com o comportamento do
    `auth-service` original), retornando o par de tokens JWT padrão do
    SimpleJWT junto com os dados do usuário autenticado.

    Reimplementa `validate()` do zero (em vez de reaproveitar a lógica do
    pai) porque o SimpleJWT amarra `username_field` ao nome do campo de
    entrada esperado por `authenticate()`, e nosso User usa `username`
    como USERNAME_FIELD — não `email`.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"] = serializers.EmailField()
        # remove o campo dinâmico criado pelo pai (baseado em USERNAME_FIELD)
        self.fields.pop(self.username_field, None)

    def validate(self, attrs):
        email = attrs.get("email")
        password = attrs.get("password")

        username = username_for_email_login(email, password)
        if username is None:
            raise AuthenticationFailed("Credenciais inválidas.", "no_active_account")

        user = authenticate(username=username, password=password)
        if not user:
            pending = pending_account(email)
            if pending is not None and pending.check_password(password):
                raise PermissionDenied(
                    {"detail": NOT_ACTIVATED, "code": "account_not_activated"},
                )
            raise AuthenticationFailed("Credenciais inválidas.", "no_active_account")

        self.user = user
        refresh = cast("RefreshToken", self.get_token(self.user))
        return {
            "refresh": str(refresh),
            "access": str(refresh.access_token),
            "user": UserSerializer(self.user).data,
        }


class LoginView(TokenObtainPairView):
    """POST /api/v1/auth/token/ — login por e-mail + senha, retorna par JWT.

    Limitado por IP (escopo `login`) e bloqueado com 429 depois de
    `LOGIN_FAILURE_LIMIT` senhas erradas para o mesmo e-mail (#99).
    """

    serializer_class = EmailTokenObtainPairSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request, *args, **kwargs):
        email = request.data.get("email") if hasattr(request.data, "get") else None
        if login_locked(request, email):
            raise Throttled(wait=settings.LOGIN_FAILURE_WINDOW, detail=LOCKOUT_MESSAGE)
        try:
            response = super().post(request, *args, **kwargs)
        except AuthenticationFailed:
            register_login_failure(request, email)
            raise
        clear_login_failures(request, email)
        # O login por JWT não dispara o sinal `user_logged_in` do Django.
        user = User.objects.get(pk=response.data["user"]["id"])
        record(Action.LOGIN, actor=user, target=user, subject_id=user.pk)
        return response


class LogoutView(TokenBlacklistView):
    """POST /api/v1/auth/logout/ — invalida o refresh token enviado (#99).

    Corpo: `{"refresh": "<token>"}`. O access token continua valendo até
    expirar (JWT_ACCESS_MINUTES); o cliente deve descartá-lo.
    """

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        # A assinatura já foi conferida acima; agora o token está na lista de
        # revogados e só abre sem essa checagem.
        token = RefreshToken(request.data["refresh"], verify=False)
        user = User.objects.filter(pk=token["user_id"]).first()
        if user is not None:
            record(Action.LOGOUT, actor=user, target=user, subject_id=user.pk)
        return response


@extend_schema(
    request=RegisterSerializer,
    responses={201: UserSerializer},
    description=(
        "Cria uma conta e manda um código por e-mail. A conta só entra depois "
        "de `POST /api/v1/auth/activate/`."
    ),
)
class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    def create(self, request, *args, **kwargs):
        # Mesma flag do cadastro do site. Levantada aqui (e não numa
        # permission class) para responder 403: com JWT, o DRF transforma
        # permissão negada de anônimo em 401.
        if not getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True):
            raise PermissionDenied("O cadastro de novas contas está desativado.")
        discard_expired_accounts()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        codes.issue(user, ACTIVATION)
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


def _code_refused():
    # Response, e não exceção: a tentativa precisa ficar gravada (accounts.codes).
    return Response({"code": [CODE_REFUSED]}, status=status.HTTP_400_BAD_REQUEST)


class ActivateView(APIView):
    """POST /api/v1/auth/activate/ — ativa a conta com o código do e-mail."""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "code_check"

    @extend_schema(request=CodeSerializer, responses={200: UserSerializer})
    def post(self, request):
        serializer = CodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = activate(**serializer.validated_data)
        if user is None:
            return _code_refused()
        return Response(UserSerializer(user).data)


class ActivationResendView(APIView):
    """POST /api/v1/auth/activate/resend/ — manda outro código de ativação. A
    resposta é a mesma, exista ou não uma conta à espera."""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "code_send"

    @extend_schema(request=EmailSerializer, responses={200: DetailSerializer})
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = pending_account(serializer.validated_data["email"])
        if user is not None:
            codes.issue(user, ACTIVATION)
        return Response({"detail": CODE_SENT})


class PasswordResetRequestView(APIView):
    """POST /api/v1/auth/password/reset/ — manda o código de recuperação. A
    resposta é a mesma, exista ou não a conta."""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "password_reset"

    @extend_schema(request=EmailSerializer, responses={200: DetailSerializer})
    def post(self, request):
        serializer = EmailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request_password_reset(serializer.validated_data["email"])
        return Response({"detail": CODE_SENT})


class PasswordResetConfirmView(APIView):
    """POST /api/v1/auth/password/reset/confirm/ — troca a senha com o código.
    Uma senha fraca não gasta o código: dá para tentar outra."""

    permission_classes = [permissions.AllowAny]
    throttle_scope = "code_check"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = account_for_reset(data["email"])
        if codes.check(user, PASSWORD_RESET, data["code"]) is None:
            return _code_refused()
        try:
            validate_password(data["new_password"], user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": exc.messages}) from exc
        finish_password_reset(user, data["new_password"])
        clear_login_failures(request, user.email)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """GET/PATCH/DELETE /api/v1/auth/me/ — dados do usuário autenticado,
    edição do perfil e exclusão da conta (#151)."""

    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "account"

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=ProfileUpdateSerializer, responses=UserSerializer)
    def patch(self, request):
        """Edita nome, bio e foto com a mesma validação do site (#106)."""
        profile = request.user.profile
        data = {
            "display_name": request.data.get("display_name", profile.display_name),
            "bio": request.data.get("bio", profile.bio),
        }
        files: MultiValueDict = MultiValueDict()
        if "avatar" in request.FILES:
            files["avatar"] = request.FILES["avatar"]
        elif "avatar" in request.data and request.data.get("avatar") in (None, ""):
            data["avatar-clear"] = "on"
        form = ProfileEditForm(data, files, instance=profile)
        if not form.is_valid():
            raise ValidationError(
                {field: [str(m) for m in msgs] for field, msgs in form.errors.items()},
            )
        form.save()
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=DeleteAccountSerializer, responses={204: None})
    def delete(self, request):
        """Exclui a conta e os dados dela; exige a senha (LGPD, art. 18)."""
        serializer = DeleteAccountSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        revoke_refresh_tokens(request.user)
        request.user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PasswordChangeView(APIView):
    """POST /api/v1/auth/password/ — troca a senha. Todos os refresh tokens
    da conta deixam de valer: os aparelhos precisam entrar de novo (#151)."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "account"

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request):
        serializer = PasswordChangeSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        revoke_refresh_tokens(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserDetailView(generics.RetrieveAPIView):
    """GET /api/v1/users/{username}/"""

    queryset = annotate_profile_counts(
        User.objects.filter(awaiting_activation=False).select_related("profile"),
    )
    serializer_class = PublicUserSerializer
    lookup_field = "username"
    # O site exige login para ver perfis; a API segue a mesma regra (#152).
    permission_classes = [permissions.IsAuthenticated]


class UserSearchView(generics.ListAPIView):
    """GET /api/v1/users/search/?q=tallys"""

    serializer_class = PublicUserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        q = self.request.query_params.get("q", "").strip().lstrip("@")
        if len(q) < MIN_SEARCH_LENGTH:
            return User.objects.none()
        return annotate_profile_counts(
            (
                User.objects.filter(username__icontains=q)
                | User.objects.filter(profile__display_name__icontains=q)
            )
            .filter(awaiting_activation=False)
            .distinct()
            .select_related("profile"),
        )[:20]


class FollowToggleView(APIView):
    """POST /api/v1/users/{user_id}/follow/ e DELETE para deixar de seguir."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"
    serializer_class = FollowActionSerializer

    @extend_schema(request=None, responses=FollowActionSerializer)
    def post(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        if target == request.user:
            return Response({"error": "Você não pode seguir a si mesmo."}, status=400)
        if is_blocked(request.user, target):
            raise PermissionDenied("Não é possível seguir este perfil.")
        Follow.objects.get_or_create(follower=request.user, followed=target)
        return Response(
            {"following": True, "followers_count": target.profile.followers_count},
        )

    @extend_schema(request=None, responses=FollowActionSerializer)
    def delete(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        Follow.objects.filter(follower=request.user, followed=target).delete()
        return Response(
            {"following": False, "followers_count": target.profile.followers_count},
        )


class BlockActionSerializer(serializers.Serializer):
    blocked = serializers.BooleanField()


class BlockToggleView(APIView):
    """POST /api/v1/users/id/{user_id}/block/ bloqueia; DELETE desbloqueia.
    Bloquear desfaz os follows nas duas direções e impede mensagens."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"
    serializer_class = BlockActionSerializer

    @extend_schema(request=None, responses=BlockActionSerializer)
    def post(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        if target == request.user:
            raise ValidationError({"detail": "Você não pode bloquear a si mesmo."})
        block_user(request.user, target)
        return Response({"blocked": True})

    @extend_schema(request=None, responses=BlockActionSerializer)
    def delete(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        unblock_user(request.user, target)
        return Response({"blocked": False})


class MessagePrivacySerializer(serializers.Serializer):
    message_privacy = serializers.ChoiceField(choices=Profile.MessagePrivacy.choices)


class MessagePrivacyView(APIView):
    """GET/PATCH /api/v1/auth/privacy/ — quem pode me mandar mensagem."""

    permission_classes = [permissions.IsAuthenticated]
    write_throttle_scope = "account"
    serializer_class = MessagePrivacySerializer

    def get(self, request):
        return Response({"message_privacy": request.user.profile.message_privacy})

    @extend_schema(request=MessagePrivacySerializer, responses=MessagePrivacySerializer)
    def patch(self, request):
        serializer = MessagePrivacySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = request.user.profile
        profile.message_privacy = serializer.validated_data["message_privacy"]
        profile.save(update_fields=["message_privacy", "updated_at"])
        return Response({"message_privacy": profile.message_privacy})


class ActivityView(generics.ListAPIView):
    """GET /api/v1/auth/activity/ — acessos e mudanças na própria conta."""

    serializer_class = ActivitySerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = AuditEvent.objects.none()

    def get_queryset(self):
        return activity_for(self.request.user)
