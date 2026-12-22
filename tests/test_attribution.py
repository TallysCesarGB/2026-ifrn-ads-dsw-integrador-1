"""Atribuição exigida pela TMDB e pela JustWatch (#154)."""

import pytest
from django.contrib.staticfiles import finders
from django.urls import reverse

from films.tests.test_views import FAKE_FILM

TMDB_NOTICE = "This product uses the TMDB API but is not endorsed or certified by TMDB."
FILM = {"media_type": "movie", "tmdb_id": 603}


def _assert_tmdb_footer(html):
    assert TMDB_NOTICE in html
    assert 'href="https://www.themoviedb.org/"' in html
    assert "images/tmdb-logo.svg" in html


def test_tmdb_logo_is_a_bundled_static_file():
    assert finders.find("images/tmdb-logo.svg")


@pytest.mark.django_db
class TestTMDBFooter:
    def test_login_page(self, client):
        _assert_tmdb_footer(client.get(reverse("accounts:login")).content.decode())

    def test_feed(self, auth_client):
        _assert_tmdb_footer(auth_client.get(reverse("posts:feed")).content.decode())

    def test_film_page(self, auth_client, mocker):
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        html = auth_client.get(reverse("films:detail", kwargs=FILM)).content.decode()
        _assert_tmdb_footer(html)


@pytest.mark.django_db
class TestJustWatchCredit:
    @pytest.mark.parametrize(
        "streaming",
        [
            {"stream": [], "rent": [], "buy": []},
            {
                "stream": [
                    {
                        "provider_id": 8,
                        "name": "Netflix",
                        "kind": "stream",
                        "logo_url": None,
                        "web_link": "https://www.netflix.com/search?q=Matrix",
                    },
                ],
                "rent": [],
                "buy": [],
            },
        ],
        ids=["sem-provedores", "com-provedores"],
    )
    def test_where_to_watch_credits_justwatch(self, auth_client, mocker, streaming):
        mocker.patch(
            "films.services.get_detail",
            return_value={**FAKE_FILM, "streaming": streaming},
        )
        html = auth_client.get(reverse("films:detail", kwargs=FILM)).content.decode()
        panel = html.split('id="tab-streaming"', 1)[1]
        assert "Dados fornecidos pela" in panel
        assert 'href="https://www.justwatch.com/br"' in panel
