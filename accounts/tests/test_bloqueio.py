"""Bloqueio de usuários e privacidade das mensagens (chat)."""

import pytest
from django.urls import reverse

from accounts.blocking import block_user
from accounts.models import Block
from accounts.models import Follow

pytestmark = pytest.mark.django_db


def test_block_removes_follows_both_ways(user, other_user):
    Follow.objects.create(follower=user, followed=other_user)
    Follow.objects.create(follower=other_user, followed=user)
    block_user(user, other_user)
    assert not Follow.objects.exists()
    assert Block.objects.between(other_user.pk, user.pk)


def test_cannot_block_self(user):
    with pytest.raises(ValueError, match="si mesmo"):
        block_user(user, user)


def test_site_toggle_block(auth_client, user, other_user):
    url = reverse("accounts:toggle_block", kwargs={"user_id": other_user.pk})
    response = auth_client.post(url)
    assert response.status_code == 302
    assert Block.objects.filter(blocker=user, blocked=other_user).exists()
    profile = auth_client.get(reverse("accounts:profile", kwargs={"username": "maria"}))
    assert "Desbloquear" in profile.content.decode()
    auth_client.post(url)
    assert not Block.objects.exists()


def test_site_toggle_respects_safe_next(auth_client, other_user):
    url = reverse("accounts:toggle_block", kwargs={"user_id": other_user.pk})
    assert auth_client.post(url, {"next": "/accounts/conta/privacidade/"}).url == (
        "/accounts/conta/privacidade/"
    )
    assert auth_client.post(url, {"next": "https://evil.example/"}).url == (
        "/accounts/perfil/maria/"
    )


def test_blocked_cannot_follow_site_or_api(auth_client, api_client, user, other_user):
    block_user(other_user, user)
    site = auth_client.post(
        reverse("accounts:toggle_follow", kwargs={"user_id": other_user.pk}),
    )
    assert site.status_code == 403
    api_client.force_authenticate(user)
    api = api_client.post(
        reverse("api-follow-toggle", kwargs={"user_id": other_user.pk}),
    )
    assert api.status_code == 403
    assert not Follow.objects.exists()


def test_api_block_and_unblock(api_client, user, other_user):
    api_client.force_authenticate(user)
    url = reverse("api-block-toggle", kwargs={"user_id": other_user.pk})
    assert api_client.post(url).data == {"blocked": True}
    assert api_client.delete(url).data == {"blocked": False}
    assert (
        api_client.post(
            reverse("api-block-toggle", kwargs={"user_id": user.pk}),
        ).status_code
        == 400
    )


def test_privacy_page(auth_client, user, other_user):
    block_user(user, other_user)
    url = reverse("accounts:privacy")
    html = auth_client.get(url).content.decode()
    assert "@maria" in html
    auth_client.post(url, {"message_privacy": "nobody"})
    user.profile.refresh_from_db()
    assert user.profile.message_privacy == "nobody"


def test_privacy_api(api_client, user):
    api_client.force_authenticate(user)
    url = reverse("api-message-privacy")
    assert api_client.get(url).data == {"message_privacy": "everyone"}
    assert (
        api_client.patch(
            url,
            {"message_privacy": "following"},
            format="json",
        ).status_code
        == 200
    )
    assert (
        api_client.patch(url, {"message_privacy": "todo"}, format="json").status_code
        == 400
    )
    user.profile.refresh_from_db()
    assert user.profile.message_privacy == "following"
