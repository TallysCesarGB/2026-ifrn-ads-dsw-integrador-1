"""Salvar para assistir, marcar como assistido e ver os assistidos."""

from http import HTTPStatus

import pytest
from django.urls import reverse
from django.utils import timezone

from films import services
from posts.models import Post
from watchlist.models import WatchlistItem

TOGGLE_URL = "/lista/movie/603/salvar/"
LIST_URL = "/lista/"
WATCHED_URL = "/lista/assistidos/"


@pytest.fixture(autouse=True)
def _tmdb(monkeypatch):
    monkeypatch.setattr(
        services,
        "get_detail",
        lambda media_type, tmdb_id, request_user_id=None: {
            "title": "Matrix",
            "poster_url": "https://image.tmdb.org/t/p/w500/matrix.jpg",
        },
    )


def _item(user, title="Matrix", tmdb_id=603, **kwargs):
    return WatchlistItem.objects.create(
        user=user,
        tmdb_id=tmdb_id,
        media_type="movie",
        title=title,
        **kwargs,
    )


@pytest.mark.django_db
class TestToggle:
    def test_saves_and_removes(self, auth_client, user):
        assert auth_client.post(TOGGLE_URL).json() == {"saved": True}
        item = user.watchlist.get()
        assert item.title == "Matrix"
        assert item.poster_url.endswith("/matrix.jpg")
        assert auth_client.post(TOGGLE_URL).json() == {"saved": False}
        assert not user.watchlist.exists()

    @pytest.mark.parametrize(
        ("error", "status"),
        [
            (services.TMDBNotFoundError, HTTPStatus.NOT_FOUND),
            (services.TMDBError, HTTPStatus.BAD_GATEWAY),
        ],
    )
    def test_unconfirmed_title_is_not_saved(
        self,
        auth_client,
        monkeypatch,
        error,
        status,
    ):
        def fail(*args, **kwargs):
            raise error

        monkeypatch.setattr(services, "get_detail", fail)
        assert auth_client.post(TOGGLE_URL).status_code == status
        assert not WatchlistItem.objects.exists()

    def test_requires_login_and_post(self, client, auth_client, user):
        response = auth_client.get(TOGGLE_URL)
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
        client.logout()
        assert client.post(TOGGLE_URL).status_code == HTTPStatus.FOUND
        assert not WatchlistItem.objects.exists()

    def test_saving_again_keeps_the_watched(self, auth_client, user):
        _item(user, watched_at=timezone.now())
        assert auth_client.post(TOGGLE_URL).json() == {"saved": True}
        assert user.watchlist.pending().count() == 1
        assert user.watchlist.watched().count() == 1
        # Tirar da lista também não mexe nos assistidos.
        auth_client.post(TOGGLE_URL)
        assert user.watchlist.watched().count() == 1


@pytest.mark.django_db
class TestWatched:
    def test_check_moves_to_watched_and_back(self, auth_client, user):
        item = _item(user)
        assert "Matrix" in auth_client.get(LIST_URL).content.decode()

        auth_client.post(reverse("watchlist:watched", args=[item.id]))
        item.refresh_from_db()
        assert item.watched_at is not None
        assert list(auth_client.get(LIST_URL).context["page_obj"]) == []
        assert list(auth_client.get(WATCHED_URL).context["page_obj"]) == [item]

        auth_client.post(reverse("watchlist:back", args=[item.id]))
        assert list(auth_client.get(LIST_URL).context["page_obj"]) == [item]
        assert list(auth_client.get(WATCHED_URL).context["page_obj"]) == []

    def test_back_when_already_saved_again(self, auth_client, user):
        watched = _item(user, watched_at=timezone.now())
        _item(user)
        response = auth_client.post(reverse("watchlist:back", args=[watched.id]))
        assert response.status_code == HTTPStatus.FOUND
        assert user.watchlist.pending().count() == 1
        assert user.watchlist.watched().count() == 1

    def test_list_is_private(self, auth_client, other_user):
        pending = _item(other_user, "Segredo")
        watched = _item(other_user, "Visto", 604, watched_at=timezone.now())
        assert "Segredo" not in auth_client.get(LIST_URL).content.decode()
        assert "Visto" not in auth_client.get(WATCHED_URL).content.decode()
        for name, item in (("watched", pending), ("back", watched)):
            response = auth_client.post(reverse(f"watchlist:{name}", args=[item.id]))
            assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.django_db
class TestFeedButton:
    def test_shows_only_what_i_have_pending(self, auth_client, user, other_user):
        for tmdb_id in (603, 604, 605):
            Post.objects.create(user=user, tmdb_id=tmdb_id, title=str(tmdb_id))
        _item(user)
        _item(user, tmdb_id=604, watched_at=timezone.now())
        _item(other_user, tmdb_id=605)
        posts = auth_client.get(reverse("posts:feed")).context["posts"]
        assert {p.tmdb_id: p.is_saved for p in posts} == {
            603: True,
            604: False,
            605: False,
        }
