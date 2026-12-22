import pytest
from django.urls import reverse

from accounts.models import Follow
from films.services import TMDBError
from posts.models import Post

MATRIX_POSTER = "https://image.tmdb.org/t/p/w500/matrix.jpg"


@pytest.fixture
def tmdb_detail(mocker):
    return mocker.patch(
        "films.services.get_detail",
        return_value={"title": "Matrix", "poster_url": MATRIX_POSTER},
    )


@pytest.mark.django_db
class TestPostListCreateAPI:
    def test_list_requires_login(self, api_client, post):
        """#152: o site exige login; a API não lista posts a anônimos."""
        assert api_client.get(reverse("api-posts")).status_code == 401

    def test_list_authenticated(self, api_auth_client, post):
        assert api_auth_client.get(reverse("api-posts")).status_code == 200

    def test_create_requires_auth(self, api_client):
        response = api_client.post(
            reverse("api-posts"),
            {"tmdb_id": 1, "media_type": "movie", "title": "Sem login"},
        )
        assert response.status_code == 401

    def test_create_post_authenticated(self, api_auth_client, user, tmdb_detail):
        response = api_auth_client.post(
            reverse("api-posts"),
            {"tmdb_id": 603, "media_type": "movie", "comment": "Excelente!"},
        )
        assert response.status_code == 201
        assert response.data["title"] == "Matrix"
        assert Post.objects.filter(user=user, title="Matrix").exists()
        tmdb_detail.assert_called_once_with("movie", 603)

    def test_title_and_poster_come_from_tmdb(self, api_auth_client, tmdb_detail):
        """#103: os valores enviados pelo cliente são ignorados."""
        response = api_auth_client.post(
            reverse("api-posts"),
            {
                "tmdb_id": 603,
                "media_type": "movie",
                "title": "Clube da Luta",
                "poster_url": "https://site-qualquer.com/pixel.gif",
            },
        )
        assert response.status_code == 201
        post = Post.objects.get()
        assert post.title == "Matrix"
        assert post.poster_url == MATRIX_POSTER

    def test_unknown_tmdb_id_returns_400(self, api_auth_client, mocker):
        response_404 = mocker.Mock(ok=False, status_code=404)
        mocker.patch("films.services._session.get", return_value=response_404)
        response = api_auth_client.post(
            reverse("api-posts"),
            {"tmdb_id": 999999999, "media_type": "movie"},
        )
        assert response.status_code == 400
        assert "tmdb_id" in response.data
        assert Post.objects.count() == 0

    def test_tmdb_unavailable_returns_502(self, api_auth_client, mocker):
        mocker.patch("films.services.get_detail", side_effect=TMDBError("fora do ar"))
        response = api_auth_client.post(
            reverse("api-posts"),
            {"tmdb_id": 603, "media_type": "movie"},
        )
        assert response.status_code == 502
        assert Post.objects.count() == 0

    @pytest.mark.parametrize(("length", "status"), [(1000, 201), (1001, 400)])
    def test_comment_limit(self, api_auth_client, tmdb_detail, length, status):
        response = api_auth_client.post(
            reverse("api-posts"),
            {"tmdb_id": 603, "media_type": "movie", "comment": "a" * length},
        )
        assert response.status_code == status


@pytest.mark.django_db
class TestFeedAPI:
    def test_requires_auth(self, api_client):
        response = api_client.get(reverse("api-feed"))
        assert response.status_code == 401

    def test_feed_falls_back_to_global(self, api_auth_client, other_user):
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="Global",
        )
        response = api_auth_client.get(reverse("api-feed"))
        assert response.status_code == 200
        titles = [p["title"] for p in response.data["results"]]
        assert "Global" in titles

    def test_feed_shows_only_followed_when_following_someone(
        self,
        api_auth_client,
        user,
        other_user,
    ):
        Follow.objects.create(follower=user, followed=other_user)
        Post.objects.create(
            user=other_user,
            tmdb_id=1,
            media_type="movie",
            title="Da Maria",
        )
        Post.objects.create(
            user=user,
            tmdb_id=2,
            media_type="movie",
            title="Do próprio usuário",
        )
        response = api_auth_client.get(reverse("api-feed"))
        titles = [p["title"] for p in response.data["results"]]
        assert "Da Maria" in titles
        assert "Do próprio usuário" not in titles


@pytest.mark.django_db
class TestPostLikeAndRecommendAPI:
    def test_like_toggle(self, api_auth_client, post):
        url = reverse("api-post-like", kwargs={"post_id": post.id})
        response = api_auth_client.post(url)
        assert response.status_code == 200
        assert response.data["liked"] is True

        response = api_auth_client.post(url)
        assert response.data["liked"] is False

    def test_recommend(self, api_auth_client, other_user):
        post = Post.objects.create(user=other_user, tmdb_id=1, title="Da Maria")
        url = reverse("api-post-recommend", kwargs={"post_id": post.id})
        response = api_auth_client.post(url)
        assert response.status_code == 200
        assert response.data == {"recommended": True, "recommendations_count": 1}


@pytest.mark.django_db
class TestPostCommentsAPI:
    def test_create_and_list(self, api_auth_client, post):
        url = reverse("api-post-comments", kwargs={"post_id": post.id})
        response = api_auth_client.post(url, {"content": "Comentário via API"})
        assert response.status_code == 201

        response = api_auth_client.get(url)
        assert response.status_code == 200
        assert response.data["results"][0]["content"] == "Comentário via API"
