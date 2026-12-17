from django.urls import path

from films import converters  # noqa: F401 (registra o converter <media_type:>)

from . import views

app_name = "forum"

urlpatterns = [
    path(
        "filmes/<media_type:media_type>/<int:tmdb_id>/forum/",
        views.forum,
        name="film",
    ),
    path("forum/<int:message_id>/excluir/", views.delete_message, name="delete"),
]
