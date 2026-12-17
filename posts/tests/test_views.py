import re

import pytest
from django.test import Client
from django.urls import reverse

from accounts.models import Follow
from films.services import TMDBError
from posts.models import Comment
from posts.models import Like
from posts.models import Post
from posts.models import Recommendation

MATRIX_POSTER = "https://image.tmdb.org/t/p/w500/matrix.jpg"


@pytest.fixture
def tmdb_detail(mocker):
    return mocker.patch(
        "films.services.get_detail",
        return_value={"title": "Matrix", "poster_url": MATRIX_POSTER},
    )


@pytest.mark.django_db
class TestFeedView:
    def test_requires_login(self, client):
        response = client.get(reverse("posts:feed"))
        assert response.status_code == 302

    def test_empty_feed_shows_call_to_action(self, auth_client):
        response = auth_client.get(reverse("posts:feed"))
        assert response.status_code == 200
        assert "Seu feed está vazio".encode() in response.content

    def test_feed_falls_back_to_global_timeline_when_not_following_anyone(
        self,
        auth_client,
        other_user,
    ):
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="De outra pessoa",
        )
        response = auth_client.get(reverse("posts:feed"))
        assert b"De outra pessoa" in response.content

    def test_feed_shows_posts_from_followed_users(self, auth_client, user, other_user):
        Follow.objects.create(follower=user, followed=other_user)
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="Indicado pela Maria",
        )
        response = auth_client.get(reverse("posts:feed"))
        assert b"Indicado pela Maria" in response.content

    def test_feed_card_shows_full_poster_with_blurred_background(
        self,
        auth_client,
        other_user,
    ):
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="Matrix",
            poster_url=MATRIX_POSTER,
        )
        html = auth_client.get(reverse("posts:feed")).content.decode()
        assert re.search(r'<img[^>]*alt="Matrix"[^>]*class="post-poster"', html)
        assert re.search(
            r'<img[^>]*class="post-poster-bg"[^>]*aria-hidden="true"',
            html,
        )

    def test_feed_card_without_poster_shows_placeholder(self, auth_client, other_user):
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="Sem pôster",
        )
        html = auth_client.get(reverse("posts:feed")).content.decode()
        assert "post-poster-empty" in html
        assert "post-poster-bg" not in html

    def test_feed_has_user_search(self, auth_client):
        """#41: a busca de usuários fica na navbar."""
        html = auth_client.get(reverse("posts:feed")).content.decode()

        assert html.count('id="userSearchInput"') == 1
        assert html.index('id="userSearchInput"') < html.index("</nav>")
        assert 'id="userSearchResults"' in html
        assert "js/user_search.js" in html

    def test_feed_pagination_endpoint(self, auth_client, post):
        response = auth_client.get(reverse("posts:feed_more") + "?page=1")
        assert response.status_code == 200
        data = response.json()
        assert "html" in data
        assert "has_next" in data


@pytest.mark.django_db
class TestNewPostView:
    def test_requires_login(self, client):
        response = client.get(reverse("posts:new_post"))
        assert response.status_code == 302

    def test_create_post_success(self, auth_client, user, tmdb_detail):
        response = auth_client.post(
            reverse("posts:new_post"),
            {
                "tmdb_id": 603,
                "media_type": "movie",
                "title": "Matrix",
                "poster_url": "https://image.tmdb.org/t/p/w500/matrix.jpg",
                "comment": "Excelente!",
            },
        )
        assert response.status_code == 302
        assert Post.objects.filter(user=user, title="Matrix").exists()
        tmdb_detail.assert_called_once_with("movie", 603)

    def test_title_and_poster_come_from_tmdb(self, auth_client, user, tmdb_detail):
        response = auth_client.post(
            reverse("posts:new_post"),
            {
                "tmdb_id": 603,
                "media_type": "movie",
                "title": "Clube da Luta",
                "poster_url": "https://image.tmdb.org/t/p/w500/outro-filme.jpg",
            },
        )
        assert response.status_code == 302
        post = Post.objects.get(user=user)
        assert post.title == "Matrix"
        assert post.poster_url == MATRIX_POSTER

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("title", "A" * 256),
            ("poster_url", "https://image.tmdb.org/t/p/w500/" + "a" * 200 + ".jpg"),
            ("poster_url", "javascript:alert(1)"),
            ("poster_url", "nao-e-uma-url"),
            ("poster_url", "https://site-qualquer.com/pixel.gif"),
            ("poster_url", "http://image.tmdb.org/t/p/w500/matrix.jpg"),
        ],
    )
    def test_rejects_invalid_title_or_poster(
        self,
        auth_client,
        tmdb_detail,
        field,
        value,
    ):
        data = {
            "tmdb_id": 603,
            "media_type": "movie",
            "title": "Matrix",
            "poster_url": MATRIX_POSTER,
        }
        data[field] = value
        response = auth_client.post(reverse("posts:new_post"), data)
        assert response.status_code == 200
        assert field in response.context["form"].errors
        assert Post.objects.count() == 0

    def test_tmdb_error_does_not_create_post(self, auth_client, mocker):
        mocker.patch(
            "films.services.get_detail",
            side_effect=TMDBError("TMDB 404: /movie/999999999"),
        )
        response = auth_client.post(
            reverse("posts:new_post"),
            {"tmdb_id": 999999999, "media_type": "movie", "title": "Inventado"},
        )
        assert response.status_code == 200
        assert Post.objects.count() == 0
        assert "confirmar" in str(next(iter(response.context["messages"])))

    def test_rejects_comment_over_limit(self, auth_client, tmdb_detail):
        """#103"""
        response = auth_client.post(
            reverse("posts:new_post"),
            {
                "tmdb_id": 603,
                "media_type": "movie",
                "title": "Matrix",
                "comment": "a" * 1001,
            },
        )
        assert response.status_code == 200
        assert Post.objects.count() == 0
        assert "1000" in str(next(iter(response.context["messages"])))
        assert 'maxlength="1000"' in str(response.context["form"]["comment"])

    def test_line_break_counts_as_one_character(self, auth_client, tmdb_detail):
        """O navegador envia CRLF, mas o `maxlength` conta um caractere."""
        response = auth_client.post(
            reverse("posts:new_post"),
            {
                "tmdb_id": 603,
                "media_type": "movie",
                "title": "Matrix",
                "comment": "a" * 499 + "\r\n" + "b" * 500,
            },
        )
        assert response.status_code == 302

    def test_create_post_missing_required_field(self, auth_client):
        response = auth_client.post(
            reverse("posts:new_post"),
            {"comment": "sem filme selecionado"},
        )
        assert response.status_code == 200
        assert Post.objects.count() == 0

    def test_page_has_no_publication_note(self, auth_client):
        html = auth_client.get(reverse("posts:new_post")).content.decode()
        assert "filas externas" not in html

    def test_success_message_disappears_by_itself(self, auth_client, tmdb_detail):
        response = auth_client.post(
            reverse("posts:new_post"),
            {"tmdb_id": 603, "media_type": "movie", "title": "Matrix"},
            follow=True,
        )
        html = response.content.decode()
        assert "Matrix" in html
        assert "publicada!" in html
        assert "data-autodismiss>" in html
        assert 'aria-label="Fechar aviso"' in html

    def test_error_message_stays_until_closed(self, auth_client):
        response = auth_client.post(
            reverse("posts:new_post"),
            {"comment": "sem filme selecionado"},
        )
        html = response.content.decode()
        assert 'class="alert error"' in html
        assert "data-autodismiss>" not in html


@pytest.mark.django_db
class TestPostActions:
    def test_toggle_like(self, auth_client, post):
        url = reverse("posts:toggle_like", kwargs={"post_id": post.id})

        response = auth_client.post(url)
        assert response.status_code == 200
        assert response.json()["liked"] is True
        assert Like.objects.filter(post=post).exists()

        response = auth_client.post(url)
        assert response.json()["liked"] is False
        assert not Like.objects.filter(post=post).exists()

    def test_recommend_post(self, auth_client, user, other_user):
        post = Post.objects.create(user=other_user, tmdb_id=1, title="Da Maria")
        url = reverse("posts:recommend", kwargs={"post_id": post.id})
        response = auth_client.post(url)
        assert response.status_code == 200
        assert response.json() == {"recommended": True, "recommendations_count": 1}
        assert Recommendation.objects.filter(
            original_post=post,
            recommended_by=user,
        ).exists()

    def test_create_and_list_comments(self, auth_client, post):
        create_url = reverse("posts:create_comment", kwargs={"post_id": post.id})
        response = auth_client.post(create_url, {"content": "Muito bom mesmo!"})
        assert response.status_code == 201
        assert Comment.objects.filter(post=post, content="Muito bom mesmo!").exists()

        list_url = reverse("posts:list_comments", kwargs={"post_id": post.id})
        response = auth_client.get(list_url)
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["content"] == "Muito bom mesmo!"

    @pytest.mark.parametrize("content", ["", "x" * 501])
    def test_create_comment_invalid_returns_400(self, auth_client, post, content):
        url = reverse("posts:create_comment", kwargs={"post_id": post.id})
        response = auth_client.post(url, {"content": content})
        assert response.status_code == 400
        assert "content" in response.json()["errors"]
        assert not Comment.objects.filter(post=post).exists()

    def test_actions_require_login(self, client, post):
        like_url = reverse("posts:toggle_like", kwargs={"post_id": post.id})
        response = client.post(like_url)
        assert response.status_code == 302


@pytest.mark.django_db
class TestCsrfAjax:
    """Regressão #39: o JS lia o token do cookie `csrftoken`, que é HttpOnly
    (CSRF_COOKIE_HTTPONLY), e todo POST via fetchJSON voltava 403. O token
    agora vem da <meta name="csrf-token"> renderizada no base.html."""

    @pytest.fixture
    def csrf_client(self, user):
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)
        return client

    @staticmethod
    def _meta_token(client):
        html = client.get(reverse("posts:feed")).content.decode()
        match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
        assert match, "base.html não expõe o token CSRF na <meta>"
        return match.group(1)

    def test_post_without_token_is_rejected(self, csrf_client, post):
        response = csrf_client.post(reverse("posts:toggle_like", args=[post.id]))
        assert response.status_code == 403

    def test_post_with_token_from_meta_tag_succeeds(self, csrf_client, post):
        token = self._meta_token(csrf_client)

        response = csrf_client.post(
            reverse("posts:toggle_like", args=[post.id]),
            HTTP_X_CSRFTOKEN=token,
        )

        assert response.status_code == 200
        assert response.json()["liked"] is True
