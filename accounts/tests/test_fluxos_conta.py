"""Trocar e recuperar a senha, excluir a conta e editar o perfil pela API (#151)."""

import re
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.tokens import RefreshToken

from forum.models import ForumMessage
from posts.models import Comment
from posts.models import Post

User = get_user_model()
PASSWORD = "senha123456"  # noqa: S105 -- senha do fixture `user`
NEW_PASSWORD = "outra-senha-forte-42"  # noqa: S105


def _refresh_works(api_client, refresh):
    response = api_client.post(reverse("api-token-refresh"), {"refresh": str(refresh)})
    return response.status_code == 200


def _png(size=(50, 50)):
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, "PNG")
    return SimpleUploadedFile("foto.png", buffer.getvalue(), content_type="image/png")


@pytest.mark.django_db
class TestSitePasswordChange:
    url = staticmethod(lambda: reverse("accounts:password_change"))

    def test_requires_login(self, client):
        assert client.get(self.url()).status_code == 302

    def test_changes_password_and_keeps_session(self, auth_client, user, api_client):
        refresh = RefreshToken.for_user(user)
        response = auth_client.post(
            self.url(),
            {
                "old_password": PASSWORD,
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
            },
        )
        assert response.status_code == 302
        assert response.url == reverse(
            "accounts:profile",
            kwargs={"username": "tallys"},
        )
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)
        assert auth_client.get(reverse("posts:feed")).status_code == 200
        assert not _refresh_works(api_client, refresh)

    def test_wrong_old_password(self, auth_client, user):
        response = auth_client.post(
            self.url(),
            {
                "old_password": "errada",
                "new_password1": NEW_PASSWORD,
                "new_password2": NEW_PASSWORD,
            },
        )
        assert response.status_code == 200
        user.refresh_from_db()
        assert user.check_password(PASSWORD)

    def test_profile_links_to_account_settings(self, auth_client, user):
        html = auth_client.get(
            reverse("accounts:profile", kwargs={"username": user.username}),
        ).content.decode()
        assert reverse("accounts:password_change") in html
        assert reverse("accounts:delete_account") in html


@pytest.mark.django_db
class TestSitePasswordReset:
    def test_login_links_to_reset(self, client):
        html = client.get(reverse("accounts:login")).content.decode()
        assert reverse("accounts:password_reset") in html

    def test_full_reset_flow(self, client, user, settings):
        settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "cineclub.test"]
        response = client.post(
            reverse("accounts:password_reset"),
            {"email": user.email},
            HTTP_HOST="cineclub.test",
        )
        assert response.status_code == 302
        assert response.url == reverse("accounts:password_reset_done")
        assert len(mail.outbox) == 1
        body = str(mail.outbox[0].body)
        # O link usa o host da requisição, não o domínio do Site (example.com).
        match = re.search(r"http://cineclub\.test(/\S*conta/redefinir/\S+/)", body)
        assert match, body
        assert "example.com" not in body

        confirm = client.get(match.group(1), follow=True)
        assert confirm.status_code == 200
        response = client.post(
            confirm.redirect_chain[-1][0],
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        assert response.url == reverse("accounts:password_reset_complete")
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)

    def test_unknown_email_sends_nothing_but_looks_the_same(self, client, db):
        response = client.post(
            reverse("accounts:password_reset"),
            {"email": "ninguem@x.com"},
        )
        assert response.url == reverse("accounts:password_reset_done")
        assert mail.outbox == []

    def test_invalid_link(self, client, user):
        url = reverse(
            "accounts:password_reset_confirm",
            kwargs={"uidb64": "xx", "token": "invalido"},
        )
        html = client.get(url).content.decode()
        assert "inválido" in html

    def test_reset_requests_are_rate_limited(self, client, user, monkeypatch):
        monkeypatch.setattr(
            ScopedRateThrottle,
            "THROTTLE_RATES",
            {**ScopedRateThrottle.THROTTLE_RATES, "password_reset": "1/hour"},
        )
        url = reverse("accounts:password_reset")
        client.post(url, {"email": user.email})
        response = client.post(url, {"email": user.email})
        assert response.url == url
        assert len(mail.outbox) == 1


@pytest.mark.django_db
class TestSiteDeleteAccount:
    url = staticmethod(lambda: reverse("accounts:delete_account"))

    def test_confirmation_page(self, auth_client):
        html = auth_client.get(self.url()).content.decode()
        assert "Excluir minha conta" in html

    def test_wrong_password_keeps_account(self, auth_client, user):
        response = auth_client.post(self.url(), {"password": "errada"})
        assert response.status_code == 200
        assert User.objects.filter(pk=user.pk).exists()

    def test_deletes_account_and_data(self, auth_client, user, post, api_client):
        refresh = RefreshToken.for_user(user)
        Comment.objects.create(post=post, user=user, content="Oi")
        ForumMessage.objects.create(
            user=user,
            media_type="movie",
            tmdb_id=603,
            content="Oi",
        )
        response = auth_client.post(self.url(), {"password": PASSWORD})
        assert response.url == reverse("accounts:login")
        assert not User.objects.filter(pk=user.pk).exists()
        assert not Post.objects.filter(user_id=user.pk).exists()
        assert not Comment.objects.filter(user_id=user.pk).exists()
        assert not ForumMessage.objects.filter(user_id=user.pk).exists()
        assert not _refresh_works(api_client, refresh)
        # A sessão acabou.
        assert auth_client.get(reverse("posts:feed")).status_code == 302


@pytest.mark.django_db
class TestAPIEditProfile:
    def test_patch_name_and_bio(self, api_auth_client, user):
        response = api_auth_client.patch(
            reverse("api-me"),
            {"display_name": "Novo Nome", "bio": "Cinéfilo"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["display_name"] == "Novo Nome"
        assert response.data["bio"] == "Cinéfilo"

    def test_partial_patch_keeps_other_fields(self, api_auth_client, user):
        user.profile.bio = "Bio antiga"
        user.profile.save()
        api_auth_client.patch(reverse("api-me"), {"display_name": "X"}, format="json")
        user.profile.refresh_from_db()
        assert user.profile.bio == "Bio antiga"

    def test_upload_avatar_is_processed(self, api_auth_client, user):
        response = api_auth_client.patch(
            reverse("api-me"),
            {"avatar": _png()},
            format="multipart",
        )
        assert response.status_code == 200
        user.profile.refresh_from_db()
        assert user.profile.avatar.name.endswith(".webp")

    def test_invalid_avatar_returns_400(self, api_auth_client):
        bogus = SimpleUploadedFile("x.png", b"nao-e-imagem", content_type="image/png")
        response = api_auth_client.patch(
            reverse("api-me"),
            {"avatar": bogus},
            format="multipart",
        )
        assert response.status_code == 400
        assert "avatar" in response.data

    def test_remove_avatar(self, api_auth_client, user):
        api_auth_client.patch(reverse("api-me"), {"avatar": _png()}, format="multipart")
        response = api_auth_client.patch(
            reverse("api-me"),
            {"avatar": None},
            format="json",
        )
        assert response.status_code == 200
        user.profile.refresh_from_db()
        assert not user.profile.avatar

    def test_requires_login(self, api_client):
        response = api_client.patch(reverse("api-me"), {"bio": "x"}, format="json")
        assert response.status_code == 401


@pytest.mark.django_db
class TestAPIPasswordChange:
    url = staticmethod(lambda: reverse("api-password-change"))

    def test_changes_password_and_revokes_refresh(self, api_auth_client, user, client):
        refresh = RefreshToken.for_user(user)
        response = api_auth_client.post(
            self.url(),
            {"old_password": PASSWORD, "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 204
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)
        anon = type(api_auth_client)()
        assert not _refresh_works(anon, refresh)

    def test_wrong_old_password(self, api_auth_client):
        response = api_auth_client.post(
            self.url(),
            {"old_password": "errada", "new_password": NEW_PASSWORD},
        )
        assert response.status_code == 400
        assert "old_password" in response.data

    def test_weak_new_password(self, api_auth_client):
        response = api_auth_client.post(
            self.url(),
            {"old_password": PASSWORD, "new_password": "123"},
        )
        assert response.status_code == 400
        assert "new_password" in response.data


@pytest.mark.django_db
class TestAPIDeleteAccount:
    def test_requires_password(self, api_auth_client, user):
        response = api_auth_client.delete(
            reverse("api-me"),
            {"password": "errada"},
            format="json",
        )
        assert response.status_code == 400
        assert User.objects.filter(pk=user.pk).exists()

    def test_deletes_account_and_revokes_tokens(self, api_auth_client, user, post):
        refresh = RefreshToken.for_user(user)
        response = api_auth_client.delete(
            reverse("api-me"),
            {"password": PASSWORD},
            format="json",
        )
        assert response.status_code == 204
        assert not User.objects.filter(pk=user.pk).exists()
        assert not Post.objects.filter(pk=post.pk).exists()
        # O access token também para de funcionar: o usuário não existe mais.
        assert api_auth_client.get(reverse("api-me")).status_code == 401
        anon = type(api_auth_client)()
        assert not _refresh_works(anon, refresh)
