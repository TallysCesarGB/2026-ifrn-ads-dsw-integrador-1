"""Popup de seguidores e seguindo no perfil."""

from http import HTTPStatus

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.models import Follow
from accounts.views import FOLLOW_LIST_PAGE_SIZE

User = get_user_model()

# Sessão, usuário logado, dono do perfil, COUNT do paginador, a página e o
# SAVEPOINT/RELEASE do ATOMIC_REQUESTS. Não cresce com o tamanho da lista.
MAX_QUERIES = 7


def _url(user, kind):
    return reverse(
        "accounts:follow_list",
        kwargs={"username": user.username, "kind": kind},
    )


@pytest.mark.django_db
class TestFollowList:
    def test_followers_and_following_are_not_mixed(self, auth_client, user, other_user):
        Follow.objects.create(follower=other_user, followed=user)
        followers = auth_client.get(_url(user, "seguidores")).json()
        assert followers["users"] == [
            {
                "username": "maria",
                "display_name": "Maria",
                "avatar_url": other_user.profile.avatar_url,
            },
        ]
        assert followers["has_next"] is False
        assert auth_client.get(_url(user, "seguindo")).json()["users"] == []
        following = auth_client.get(_url(other_user, "seguindo")).json()["users"]
        assert [u["username"] for u in following] == [user.username]

    def test_pages_without_n_plus_1(
        self,
        auth_client,
        user,
        django_assert_max_num_queries,
    ):
        total = FOLLOW_LIST_PAGE_SIZE + 1
        for i in range(total):
            fan = User.objects.create_user(
                username=f"fa{i}",
                email=f"fa{i}@ifrn.edu.br",
            )
            Follow.objects.create(follower=fan, followed=user)
        url = _url(user, "seguidores")
        with django_assert_max_num_queries(MAX_QUERIES):
            first = auth_client.get(url).json()
        second = auth_client.get(f"{url}?page=2").json()
        assert first["has_next"] is True
        assert second["has_next"] is False
        names = [u["username"] for u in first["users"] + second["users"]]
        # Sem repetir nem pular ninguém, do mais recente para o mais antigo.
        assert names == [f"fa{i}" for i in reversed(range(total))]

    def test_requires_login(self, client, user):
        assert client.get(_url(user, "seguidores")).status_code == HTTPStatus.FOUND

    def test_unknown_user_or_list(self, auth_client, user):
        missing = "/accounts/perfil/ninguem/seguidores/"
        assert auth_client.get(missing).status_code == HTTPStatus.NOT_FOUND
        other = f"/accounts/perfil/{user.username}/outros/"
        assert auth_client.get(other).status_code == HTTPStatus.NOT_FOUND

    def test_profile_has_the_popup_buttons(self, auth_client, user):
        html = auth_client.get(
            reverse("accounts:profile", kwargs={"username": user.username}),
        ).content.decode()
        assert _url(user, "seguidores") in html
        assert _url(user, "seguindo") in html
