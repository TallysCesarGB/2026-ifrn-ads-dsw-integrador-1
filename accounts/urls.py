from django.urls import path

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
    path("buscar/", views.search_users, name="search_users"),
]
