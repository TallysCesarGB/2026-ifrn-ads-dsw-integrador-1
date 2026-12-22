import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

User = get_user_model()


@pytest.mark.django_db
class TestRegisterAPI:
    def test_register_success(self, api_client):
        url = reverse("api-register")
        response = api_client.post(
            url,
            {
                "username": "novo_api",
                "email": "novo_api@example.com",
                "password": "SenhaForte123",
                "display_name": "Novo API",
            },
        )
        assert response.status_code == 201
        assert User.objects.filter(username="novo_api").exists()

    def test_register_weak_password_rejected(self, api_client):
        url = reverse("api-register")
        response = api_client.post(
            url,
            {"username": "fraco", "email": "fraco@example.com", "password": "123"},
        )
        assert response.status_code == 400

    def test_register_blocked_when_registration_disabled(self, api_client, settings):
        settings.ACCOUNT_ALLOW_REGISTRATION = False
        response = api_client.post(
            reverse("api-register"),
            {
                "username": "novo_api",
                "email": "novo_api@example.com",
                "password": "SenhaForte123",
            },
        )
        assert response.status_code == 403
        assert response.data["detail"] == "O cadastro de novas contas está desativado."
        assert not User.objects.filter(username="novo_api").exists()


@pytest.mark.django_db
class TestLoginAPI:
    def test_login_returns_jwt_pair(self, api_client, user):
        url = reverse("api-token-obtain")
        response = api_client.post(
            url,
            {"email": user.email, "password": "senha123456"},
        )
        assert response.status_code == 200
        assert "access" in response.data
        assert "refresh" in response.data
        assert response.data["user"]["username"] == user.username

    def test_login_wrong_password(self, api_client, user):
        url = reverse("api-token-obtain")
        response = api_client.post(url, {"email": user.email, "password": "errada"})
        assert response.status_code == 401

    def test_login_unknown_email(self, api_client, user):
        url = reverse("api-token-obtain")
        response = api_client.post(
            url,
            {"email": "ninguem@example.com", "password": "senha123456"},
        )
        assert response.status_code == 401
        assert "access" not in response.data


@pytest.mark.django_db
class TestMeAPI:
    def test_me_requires_auth(self, api_client):
        response = api_client.get(reverse("api-me"))
        assert response.status_code == 401

    def test_me_returns_current_user(self, api_auth_client, user):
        response = api_auth_client.get(reverse("api-me"))
        assert response.status_code == 200
        assert response.data["username"] == user.username


@pytest.mark.django_db
class TestFollowAPI:
    def test_follow_via_api(self, api_auth_client, other_user):
        url = reverse("api-follow-toggle", kwargs={"user_id": other_user.id})
        response = api_auth_client.post(url)
        assert response.status_code == 200
        assert response.data["following"] is True

        response = api_auth_client.delete(url)
        assert response.status_code == 200
        assert response.data["following"] is False
        assert response.data["followers_count"] == 0

    def test_cannot_follow_self(self, api_auth_client, user):
        url = reverse("api-follow-toggle", kwargs={"user_id": user.id})
        response = api_auth_client.post(url)
        assert response.status_code == 400
        assert response.data["error"] == "Você não pode seguir a si mesmo."

    def test_unfollow_when_not_following(self, api_auth_client, other_user):
        url = reverse("api-follow-toggle", kwargs={"user_id": other_user.id})
        response = api_auth_client.delete(url)
        assert response.status_code == 200
        assert response.data == {"following": False, "followers_count": 0}

    def test_unfollow_unknown_user(self, api_auth_client):
        url = reverse("api-follow-toggle", kwargs={"user_id": 999999})
        assert api_auth_client.delete(url).status_code == 404


@pytest.mark.django_db
class TestUserSearchAPI:
    def test_search_users(self, api_auth_client, other_user):
        url = reverse("api-user-search") + "?q=maria"
        response = api_auth_client.get(url)
        assert response.status_code == 200
        usernames = [u["username"] for u in response.data["results"]]
        assert "maria" in usernames


@pytest.mark.django_db
class TestPublicUserPrivacy:
    def test_user_detail_hides_email(self, api_auth_client, other_user):
        url = reverse("api-user-detail", kwargs={"username": other_user.username})
        response = api_auth_client.get(url)
        assert response.status_code == 200
        assert "email" not in response.data

    def test_user_search_hides_email(self, api_auth_client, other_user):
        response = api_auth_client.get(reverse("api-user-search") + "?q=maria")
        assert response.status_code == 200
        assert response.data["results"]
        assert all("email" not in u for u in response.data["results"])

    @pytest.mark.parametrize("route", ["detail", "search"])
    def test_user_routes_require_login(self, api_client, other_user, route):
        """#152: anônimos não listam usuários nem veem perfis pela API."""
        if route == "detail":
            url = reverse("api-user-detail", kwargs={"username": other_user.username})
        else:
            url = reverse("api-user-search") + "?q=maria"
        assert api_client.get(url).status_code == 401

    def test_me_still_returns_own_email(self, api_auth_client, user):
        response = api_auth_client.get(reverse("api-me"))
        assert response.data["email"] == user.email
