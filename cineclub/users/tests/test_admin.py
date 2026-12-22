import re
from http import HTTPStatus
from pathlib import Path

from django.contrib.staticfiles import finders
from django.urls import reverse

from cineclub.users.models import User


class TestAdminSite:
    def test_lives_at_admcc_and_not_at_admin(self, admin_client):
        assert reverse("admin:index") == "/admcc/"
        assert admin_client.get("/admin/").status_code == HTTPStatus.NOT_FOUND

    def test_uses_jazzmin_without_external_assets(self, admin_client):
        html = admin_client.get("/admcc/").content.decode()
        assert "css/admin.css" in html
        assert "fonts.googleapis.com" not in html

    def test_files_used_by_the_css_exist(self):
        found = finders.find("css/admin.css")
        assert isinstance(found, str)
        css = Path(found)
        urls = re.findall(r"url\('([^']+)'\)", css.read_text())
        assert urls
        assert [u for u in urls if not (css.parent / u).exists()] == []


class TestUserAdmin:
    def test_changelist(self, admin_client):
        url = reverse("admin:users_user_changelist")
        response = admin_client.get(url)
        assert response.status_code == HTTPStatus.OK

    def test_search(self, admin_client):
        url = reverse("admin:users_user_changelist")
        response = admin_client.get(url, data={"q": "test"})
        assert response.status_code == HTTPStatus.OK

    def test_add(self, admin_client):
        url = reverse("admin:users_user_add")
        response = admin_client.get(url)
        assert response.status_code == HTTPStatus.OK

        response = admin_client.post(
            url,
            data={
                "username": "test",
                "password1": "My_R@ndom-P@ssw0rd",
                "password2": "My_R@ndom-P@ssw0rd",
            },
        )
        assert response.status_code == HTTPStatus.FOUND
        assert User.objects.filter(username="test").exists()

    def test_view_user(self, admin_client):
        user = User.objects.get(username="admin")
        url = reverse("admin:users_user_change", kwargs={"object_id": user.pk})
        response = admin_client.get(url)
        assert response.status_code == HTTPStatus.OK
