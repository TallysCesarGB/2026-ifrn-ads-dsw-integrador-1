from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework import permissions
from rest_framework import serializers
from rest_framework import status
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import Throttled
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenBlacklistView
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import Follow
from .models import annotate_profile_counts
from .models import username_for_email_login
from .serializers import FollowActionSerializer
from .serializers import PublicUserSerializer
from .serializers import RegisterSerializer
from .serializers import UserSerializer
from .throttling import LOCKOUT_MESSAGE
from .throttling import clear_login_failures
from .throttling import login_locked
from .throttling import register_login_failure

User = get_user_model()

MIN_SEARCH_LENGTH = 2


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
            raise AuthenticationFailed("Credenciais inválidas.", "no_active_account")

        self.user = user
        refresh = self.get_token(self.user)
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
        return response


class LogoutView(TokenBlacklistView):
    """POST /api/v1/auth/logout/ — invalida o refresh token enviado (#99).

    Corpo: `{"refresh": "<token>"}`. O access token continua valendo até
    expirar (JWT_ACCESS_MINUTES); o cliente deve descartá-lo.
    """


class ThrottledObtainAuthToken(ObtainAuthToken):
    """POST /api/auth-token/ — token do DRF herdado do cookiecutter, agora
    com o mesmo limite do login (a remoção da rota fica para o #105)."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"


@extend_schema(
    request=RegisterSerializer,
    responses={201: UserSerializer},
    description="Cria uma nova conta de usuário no CineClub.",
)
class RegisterView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "register"

    def create(self, request, *args, **kwargs):
        # Mesma flag dos adapters do allauth. Levantada aqui (e não numa
        # permission class) para responder 403: com JWT, o DRF transforma
        # permissão negada de anônimo em 401.
        if not getattr(settings, "ACCOUNT_ALLOW_REGISTRATION", True):
            raise PermissionDenied("O cadastro de novas contas está desativado.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class MeView(APIView):
    """GET /api/v1/auth/me/ — dados do usuário autenticado."""

    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class UserDetailView(generics.RetrieveAPIView):
    """GET /api/v1/users/{username}/"""

    queryset = annotate_profile_counts(User.objects.select_related("profile"))
    serializer_class = PublicUserSerializer
    lookup_field = "username"
    permission_classes = [permissions.AllowAny]


class UserSearchView(generics.ListAPIView):
    """GET /api/v1/users/search/?q=tallys"""

    serializer_class = PublicUserSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        q = self.request.query_params.get("q", "").strip().lstrip("@")
        if len(q) < MIN_SEARCH_LENGTH:
            return User.objects.none()
        return annotate_profile_counts(
            (
                User.objects.filter(username__icontains=q)
                | User.objects.filter(profile__display_name__icontains=q)
            )
            .distinct()
            .select_related("profile"),
        )[:20]


class FollowToggleView(APIView):
    """POST /api/v1/users/{user_id}/follow/ e DELETE para deixar de seguir."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = FollowActionSerializer

    @extend_schema(request=None, responses=FollowActionSerializer)
    def post(self, request, user_id):
        target = get_object_or_404(User, id=user_id)
        if target == request.user:
            return Response({"error": "Você não pode seguir a si mesmo."}, status=400)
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
