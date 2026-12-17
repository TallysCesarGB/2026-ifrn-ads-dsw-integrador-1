"""#45: recomendações aparecem para os seguidores e não podem ser duplicadas."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone

from accounts.models import Follow
from posts.models import Post
from posts.models import Recommendation

User = get_user_model()


@pytest.fixture
def joao(db):
    return User.objects.create_user(
        username="joao",
        email="joao@ifrn.edu.br",
        password="senha123456",
    )


@pytest.fixture
def maria_post(other_user):
    return Post.objects.create(user=other_user, tmdb_id=10, title="Post da Maria")


def recommend_url(post):
    return reverse("posts:recommend", kwargs={"post_id": post.id})


@pytest.mark.django_db
class TestToggle:
    def test_second_click_undoes(self, auth_client, maria_post, user):
        auth_client.post(recommend_url(maria_post))
        response = auth_client.post(recommend_url(maria_post))

        assert response.json() == {"recommended": False, "recommendations_count": 0}
        assert not Recommendation.objects.filter(recommended_by=user).exists()

    def test_cannot_duplicate_in_database(self, maria_post, user):
        Recommendation.objects.create(original_post=maria_post, recommended_by=user)
        with pytest.raises(IntegrityError):
            Recommendation.objects.create(original_post=maria_post, recommended_by=user)

    def test_cannot_recommend_own_post(self, auth_client, post):
        response = auth_client.post(recommend_url(post))

        assert response.status_code == 400
        assert not Recommendation.objects.exists()

    def test_requires_post_method(self, auth_client, maria_post):
        assert auth_client.get(recommend_url(maria_post)).status_code == 405

    def test_api_toggle_and_own_post(self, api_auth_client, maria_post, post):
        url = reverse("api-post-recommend", kwargs={"post_id": maria_post.id})
        assert api_auth_client.post(url).data["recommended"] is True
        assert api_auth_client.post(url).data["recommended"] is False

        own = reverse("api-post-recommend", kwargs={"post_id": post.id})
        assert api_auth_client.post(own).status_code == 400


@pytest.mark.django_db
class TestFeed:
    def test_followers_see_recommended_post(
        self,
        auth_client,
        user,
        other_user,
        joao,
    ):
        """tallys segue joao; joao recomenda um post da maria (que tallys não
        segue) → o post aparece no feed de tallys com "@joao recomendou"."""
        Follow.objects.create(follower=user, followed=joao)
        Post.objects.create(user=joao, tmdb_id=1, title="Post do Joao")
        maria_post = Post.objects.create(user=other_user, tmdb_id=2, title="Da Maria")
        Recommendation.objects.create(original_post=maria_post, recommended_by=joao)

        html = auth_client.get(reverse("posts:feed")).content.decode()

        assert "Da Maria" in html
        assert "@joao</a> recomendou" in html

    def test_recommendation_from_unfollowed_user_is_hidden(
        self,
        auth_client,
        user,
        other_user,
        joao,
    ):
        Follow.objects.create(follower=user, followed=joao)
        Post.objects.create(user=joao, tmdb_id=1, title="Post do Joao")
        maria_post = Post.objects.create(user=other_user, tmdb_id=2, title="Da Maria")
        # Quem recomenda é alguém que tallys não segue.
        stranger = User.objects.create_user(username="ze", password="senha123456")
        Recommendation.objects.create(original_post=maria_post, recommended_by=stranger)

        html = auth_client.get(reverse("posts:feed")).content.decode()

        assert "Da Maria" not in html
        assert "recomendou" not in html

    def test_post_appears_once_with_several_recommenders(
        self,
        api_auth_client,
        user,
        other_user,
        joao,
    ):
        ze = User.objects.create_user(username="ze", password="senha123456")
        Follow.objects.create(follower=user, followed=joao)
        Follow.objects.create(follower=user, followed=ze)
        maria_post = Post.objects.create(user=other_user, tmdb_id=2, title="Da Maria")
        Recommendation.objects.create(original_post=maria_post, recommended_by=joao)
        Recommendation.objects.create(original_post=maria_post, recommended_by=ze)

        results = api_auth_client.get("/api/v1/feed/").data["results"]

        assert [r["id"] for r in results] == [maria_post.id]
        assert results[0]["recommended_by"] == "ze"
        assert results[0]["recommendations_count"] == 2

    def test_recommendation_bumps_post_to_top(
        self,
        auth_client,
        user,
        other_user,
        joao,
    ):
        Follow.objects.create(follower=user, followed=joao)
        old = Post.objects.create(user=other_user, tmdb_id=2, title="Antigo da Maria")
        Post.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=3),
        )
        Post.objects.create(user=joao, tmdb_id=1, title="Novo do Joao")
        Recommendation.objects.create(original_post=old, recommended_by=joao)

        posts = list(auth_client.get(reverse("posts:feed")).context["posts"])

        assert [p.title for p in posts] == ["Antigo da Maria", "Novo do Joao"]

    def test_own_post_recommended_by_followed_is_not_in_feed(
        self,
        auth_client,
        user,
        post,
        joao,
    ):
        Follow.objects.create(follower=user, followed=joao)
        Post.objects.create(user=joao, tmdb_id=1, title="Post do Joao")
        Recommendation.objects.create(original_post=post, recommended_by=joao)

        posts = list(auth_client.get(reverse("posts:feed")).context["posts"])

        assert [p.title for p in posts] == ["Post do Joao"]

    def test_button_state(self, auth_client, user, other_user, post):
        maria_post = Post.objects.create(user=other_user, tmdb_id=2, title="Da Maria")
        Recommendation.objects.create(original_post=maria_post, recommended_by=user)

        html = auth_client.get(reverse("posts:feed")).content.decode()

        # Um botão só (o post da maria); o próprio post não tem "Recomendar".
        assert html.count('class="recommend-btn') == 1
        assert 'class="recommend-btn recommended"' in html
        assert "Recomendado" in html
