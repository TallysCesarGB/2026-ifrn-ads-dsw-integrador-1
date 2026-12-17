from django.urls import path

from films import converters  # noqa: F401 (registra o converter <media_type:>)

from . import views

app_name = "watchlist"

urlpatterns = [
    path("", views.watchlist, name="list"),
    path("assistidos/", views.watched, name="watched_list"),
    path(
        "<media_type:media_type>/<int:tmdb_id>/salvar/",
        views.toggle_saved,
        name="toggle",
    ),
    path("<int:item_id>/assistido/", views.mark_watched, name="watched"),
    path("<int:item_id>/voltar/", views.back_to_list, name="back"),
]
