"""Dados de usuários que não devem sair para terceiros (#152)."""

from urllib.parse import unquote

import pytest
from django.contrib.auth.hashers import make_password
from django.urls import reverse

from accounts.avatars import initials_avatar
from accounts.models import username_for_email_login
from films import services
from films.tests.test_views import FAKE_FILM


class TestInitialsAvatar:
    @pytest.mark.parametrize(
        ("name", "initials"),
        [
            ("Tallys Cesar", "TC"),
            ("maria", "M"),
            ("joao.silva_2", "JS"),
            ("ana+teste@x", "AT"),
            ("", "?"),
        ],
    )
    def test_initials(self, name, initials):
        assert f">{initials}<" in unquote(initials_avatar(name))

    def test_escapes_markup(self):
        svg = unquote(initials_avatar("<script>"))
        assert "<script" not in svg.lower()
        assert "&lt;" in svg

    def test_safe_inside_html_attribute_and_js_string(self):
        url = initials_avatar("Nome \"com\" <aspas> & 'apóstrofo'")
        for char in "\"'<> ":
            assert char not in url

    def test_same_seed_same_color(self):
        assert initials_avatar("Maria", seed="maria") == initials_avatar(
            "Maria",
            seed="maria",
        )
        assert initials_avatar("Maria", seed="maria") != initials_avatar(
            "Maria",
            seed="maria2",
        )


@pytest.mark.django_db
class TestNoThirdPartyRequests:
    def test_cast_without_photo_uses_local_avatar(self, auth_client, mocker):
        film = {**FAKE_FILM, "cast": [{"name": "Ator Sem Foto", "photo_url": None}]}
        mocker.patch("films.services.get_detail", return_value=film)
        html = auth_client.get(
            reverse("films:detail", kwargs={"media_type": "movie", "tmdb_id": 603}),
        ).content.decode()
        assert "dicebear" not in html
        assert 'src="data:image/svg+xml,' in html

    def test_feed_has_no_dicebear(self, auth_client, post):
        assert "dicebear" not in auth_client.get(reverse("posts:feed")).content.decode()

    def test_trailer_uses_youtube_nocookie(self):
        videos = [{"site": "YouTube", "type": "Trailer", "key": "abc"}]
        trailer = services._pick_trailer(videos)  # noqa: SLF001
        assert trailer is not None
        url = trailer["url"]
        assert url.startswith("https://www.youtube-nocookie.com/embed/abc?")


@pytest.mark.django_db
class TestEmailEnumeration:
    def test_unknown_email_still_hashes_the_password(self, mocker):
        """Sem o hash, e-mail inexistente responderia mais rápido que senha
        errada e o tempo revelaria quem tem conta."""
        hasher = mocker.patch(
            "django.contrib.auth.base_user.make_password",
            side_effect=make_password,
        )
        assert username_for_email_login("ninguem@x.com", "senha123456") is None
        hasher.assert_called_once()

    def test_known_email_still_works(self, user):
        assert username_for_email_login(user.email, "senha123456") == user.username
