"""Content-Security-Policy sem 'unsafe-inline' (#153)."""

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from films.tests.test_views import FAKE_FILM

APPS_DIR = Path(settings.APPS_DIR)
INLINE_HANDLER = re.compile(r"<[^>]+\son[a-z]+\s*=", re.IGNORECASE)
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE)
INLINE_STYLE = re.compile(r"<[^>]+\sstyle\s*=", re.IGNORECASE)


def _assert_no_inline(html, where):
    assert not INLINE_SCRIPT.search(html), f"script inline em {where}"
    assert not INLINE_HANDLER.search(html), f"handler on...= em {where}"
    assert not INLINE_STYLE.search(html), f"style= em {where}"


@pytest.mark.django_db
class TestHeader:
    def test_policy_is_sent_without_unsafe_inline(self, client):
        response = client.get(reverse("accounts:login"))
        header = (
            response.headers.get("Content-Security-Policy-Report-Only")
            or (response.headers["Content-Security-Policy"])
        )
        assert "default-src 'self'" in header
        assert "script-src 'self'" in header
        assert "object-src 'none'" in header
        assert "frame-ancestors 'none'" in header
        assert "frame-src https://www.youtube-nocookie.com" in header
        assert "unsafe-inline" not in header
        assert "unsafe-eval" not in header

    def test_enforced_policy(self, client, settings):
        """DJANGO_CSP_ENFORCE=True troca para o cabeçalho que bloqueia."""
        settings.SECURE_CSP = settings.CONTENT_SECURITY_POLICY
        settings.SECURE_CSP_REPORT_ONLY = {}
        response = client.get(reverse("accounts:login"))
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]


@pytest.mark.django_db
class TestPagesHaveNoInlineCode:
    def test_login_page(self, client):
        _assert_no_inline(
            client.get(reverse("accounts:login")).content.decode(),
            "login",
        )

    def test_logged_in_pages(self, auth_client, user, post, mocker):
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        film = {"media_type": "movie", "tmdb_id": 603}
        urls = [
            reverse("posts:feed"),
            reverse("posts:new_post"),
            reverse("films:detail", kwargs=film),
            reverse("forum:film", kwargs=film),
            reverse("accounts:profile", kwargs={"username": user.username}),
            reverse("accounts:profile", kwargs={"username": user.username}) + "?edit=1",
            reverse("watchlist:list"),
        ]
        for url in urls:
            response = auth_client.get(url)
            assert response.status_code == 200, url
            _assert_no_inline(response.content.decode(), url)


def _files(pattern):
    # E-mails ficam de fora: não passam pela CSP do site, e os leitores de e-mail
    # só respeitam o estilo embutido.
    return sorted(p for p in APPS_DIR.glob(pattern) if p.parent.name != "emails")


@pytest.mark.parametrize(
    "path",
    _files("templates/**/*.html"),
    ids=lambda p: str(p.relative_to(APPS_DIR)),
)
def test_templates_have_no_inline_code(path):
    _assert_no_inline(path.read_text(), path.name)


@pytest.mark.parametrize(
    "path",
    _files("static/js/*.js"),
    ids=lambda p: p.name,
)
def test_js_builds_no_inline_styles_or_handlers(path):
    source = path.read_text()
    assert not INLINE_STYLE.search(source), f"style= no HTML montado em {path.name}"
    assert not INLINE_HANDLER.search(source), f"on...= no HTML montado em {path.name}"


def test_new_post_escapes_poster_url():
    source = (APPS_DIR / "static/js/new_post.js").read_text()
    assert "${film.poster_url}" not in source
    assert "escapeAttr(film.poster_url)" in source
