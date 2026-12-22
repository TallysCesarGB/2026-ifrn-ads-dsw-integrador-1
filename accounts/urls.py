from django.urls import path

from . import account_views
from . import converters  # noqa: F401 (registra o converter <follow_list:>)
from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.auth_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("perfil/<str:username>/", views.profile_view, name="profile"),
    path(
        "perfil/<str:username>/mais/",
        views.profile_posts_more,
        name="profile_posts_more",
    ),
    path(
        "perfil/<str:username>/<follow_list:kind>/",
        views.follow_list,
        name="follow_list",
    ),
    path("seguir/<int:user_id>/", views.toggle_follow, name="toggle_follow"),
    path("bloquear/<int:user_id>/", views.toggle_block, name="toggle_block"),
    path("conta/privacidade/", account_views.privacy, name="privacy"),
    path("conta/atividade/", account_views.activity, name="activity"),
    path("buscar/", views.search_users, name="search_users"),
    # Fluxos de conta (#151)
    path(
        "conta/senha/",
        account_views.PasswordChangeView.as_view(),
        name="password_change",
    ),
    path("conta/excluir/", account_views.delete_account, name="delete_account"),
    path(
        "conta/recuperar-senha/",
        account_views.PasswordResetView.as_view(),
        name="password_reset",
    ),
    path(
        "conta/recuperar-senha/codigo/",
        account_views.password_reset_code,
        name="password_reset_code",
    ),
    path(
        "conta/recuperar-senha/nova/",
        account_views.password_reset_new,
        name="password_reset_new",
    ),
    path(
        "conta/recuperar-senha/concluido/",
        account_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    # Ativação da conta por código
    path("conta/ativar/", account_views.activate_account, name="activate"),
    path(
        "conta/ativar/reenviar/",
        account_views.resend_activation,
        name="activate_resend",
    ),
]
