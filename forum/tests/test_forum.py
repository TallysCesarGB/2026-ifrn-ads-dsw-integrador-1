"""Fórum de cada filme/série, aberto a todos os usuários."""

from http import HTTPStatus

import pytest
from django.urls import reverse

from films import services
from forum.models import ForumMessage
from forum.views import FORUM_PAGE_SIZE
from posts.models import Post

URL = "/filmes/movie/603/forum/"
MAX_QUERIES = 10


@pytest.fixture(autouse=True)
def _tmdb(monkeypatch):
    def get_detail(media_type, tmdb_id, request_user_id=None):
        return {
            "tmdb_id": tmdb_id,
            "media_type": media_type,
            "title": "Matrix",
            "poster_url": None,
        }

    monkeypatch.setattr(services, "get_detail", get_detail)


def _message(user, content="Que final!", **kwargs):
    data = {"tmdb_id": 603, "media_type": "movie", **kwargs}
    return ForumMessage.objects.create(user=user, content=content, **data)


@pytest.mark.django_db
class TestForumPage:
    def test_shows_messages_from_people_i_do_not_follow(self, auth_client, other_user):
        _message(other_user)
        html = auth_client.get(URL).content.decode()
        assert "Que final!" in html
        assert "@maria" in html

    def test_each_title_has_its_own_forum(self, auth_client, other_user):
        _message(other_user, "De outro filme", tmdb_id=604)
        _message(other_user, "Da série", media_type="tv")
        html = auth_client.get(URL).content.decode()
        assert "De outro filme" not in html
        assert "Da série" not in html

    def test_requires_login(self, client, db):
        response = client.get(URL)
        assert response.status_code == HTTPStatus.FOUND
        assert reverse("accounts:login") in response["Location"]

    def test_content_is_escaped(self, auth_client, other_user):
        _message(other_user, "<script>alert(1)</script>")
        html = auth_client.get(URL).content.decode()
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

    def test_unknown_title_is_404(self, auth_client, monkeypatch):
        def not_found(*args, **kwargs):
            raise services.TMDBNotFoundError

        monkeypatch.setattr(services, "get_detail", not_found)
        assert auth_client.get(URL).status_code == HTTPStatus.NOT_FOUND
        response = auth_client.post(URL, {"content": "Oi"})
        assert response.status_code == HTTPStatus.NOT_FOUND
        assert not ForumMessage.objects.exists()

    def test_tmdb_down_uses_a_published_post(self, auth_client, user, monkeypatch):
        def down(*args, **kwargs):
            raise services.TMDBError

        monkeypatch.setattr(services, "get_detail", down)
        assert auth_client.get(URL).status_code == HTTPStatus.NOT_FOUND
        Post.objects.create(user=user, tmdb_id=603, title="Matrix salvo")
        assert "Matrix salvo" in auth_client.get(URL).content.decode()

    def test_pages_without_n_plus_1(
        self,
        auth_client,
        user,
        other_user,
        django_assert_max_num_queries,
    ):
        for i in range(FORUM_PAGE_SIZE + 1):
            topic = _message(other_user, f"Tópico {i}.")
            _message(user, "Resposta", parent=topic)
        with django_assert_max_num_queries(MAX_QUERIES):
            first = auth_client.get(URL)
        assert len(first.context["page_obj"]) == FORUM_PAGE_SIZE
        assert "Tópico 0." not in first.content.decode()
        assert "Tópico 0." in auth_client.get(f"{URL}?page=2").content.decode()


@pytest.mark.django_db
class TestPublish:
    def test_message(self, auth_client, user):
        response = auth_client.post(URL, {"content": "Adorei"})
        message = ForumMessage.objects.get()
        assert response.status_code == HTTPStatus.FOUND
        assert response["Location"] == f"{URL}#mensagem-{message.id}"
        assert (message.user, message.tmdb_id, message.media_type, message.parent) == (
            user,
            603,
            "movie",
            None,
        )

    def test_reply_returns_to_the_same_page(self, auth_client, other_user):
        topic = _message(other_user)
        data = {"content": "Concordo", "parent": topic.id}
        response = auth_client.post(f"{URL}?page=2", data)
        reply = topic.replies.get()
        assert response["Location"] == f"{URL}?page=2#mensagem-{reply.id}"

    def test_cannot_reply_to_invalid_parent(self, auth_client, other_user):
        topic = _message(other_user)
        invalid = [
            _message(other_user, parent=topic),
            _message(other_user, tmdb_id=604),
            _message(other_user, is_removed=True),
        ]
        total = ForumMessage.objects.count()
        for parent in invalid:
            data = {"content": "Oi", "parent": parent.id}
            response = auth_client.post(URL, data)
            assert response.status_code == HTTPStatus.NOT_FOUND
        assert ForumMessage.objects.count() == total

    @pytest.mark.parametrize("content", ["", "   ", "x" * 1001])
    def test_invalid_content(self, auth_client, content):
        response = auth_client.post(URL, {"content": content})
        assert response.status_code == HTTPStatus.OK
        assert not ForumMessage.objects.exists()


@pytest.mark.django_db
class TestDelete:
    def _delete(self, client, message):
        return client.post(reverse("forum:delete", args=[message.id]))

    def test_only_the_author(self, auth_client, user, other_user):
        theirs, mine = _message(other_user), _message(user)
        assert self._delete(auth_client, theirs).status_code == HTTPStatus.FORBIDDEN
        assert self._delete(auth_client, mine).status_code == HTTPStatus.FOUND
        assert list(ForumMessage.objects.all()) == [theirs]

    def test_get_does_not_delete(self, auth_client, user):
        url = reverse("forum:delete", args=[_message(user).id])
        assert auth_client.get(url).status_code == HTTPStatus.METHOD_NOT_ALLOWED
        assert ForumMessage.objects.exists()

    def test_replies_from_others_survive(self, auth_client, user, other_user):
        topic = _message(user, "Texto secreto")
        reply = _message(other_user, "Minha resposta", parent=topic)
        self._delete(auth_client, topic)
        html = auth_client.get(URL).content.decode()
        assert "Minha resposta" in html
        assert "Texto secreto" not in html
        topic.refresh_from_db()
        assert topic.content == ""
        # Sem a última resposta, a mensagem removida também some.
        reply.remove()
        assert not ForumMessage.objects.exists()


@pytest.mark.django_db
class TestFeedLink:
    def test_count_matches_the_title(self, auth_client, user, other_user):
        Post.objects.create(user=user, tmdb_id=603, media_type="movie", title="Matrix")
        Post.objects.create(user=user, tmdb_id=603, media_type="tv", title="Outra")
        topic = _message(other_user)
        _message(user, parent=topic)
        _message(user, "", is_removed=True)
        response = auth_client.get(reverse("posts:feed"))
        html = response.content.decode()
        # Na barra de ações, logo depois de "Ver filme".
        forum_link = html.index(URL)
        assert (
            "Ver filme" in html[html.rindex("post-actions", 0, forum_link) : forum_link]
        )
        assert "post-body" in html[forum_link:]
        assert html.count(URL) == 1
        counts = {p.media_type: p.forum_count for p in response.context["posts"]}
        assert counts == {"movie": 2, "tv": 0}
