import re
from http import HTTPStatus
from pathlib import Path

import pytest
from django.contrib.auth.models import Permission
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


class TestStaffCannotBecomeSuperadmin:
    """A auditoria é só do superadmin: editar usuários não pode ser um atalho."""

    @pytest.fixture
    def staff_client(self, client, user):
        user.is_staff = True
        user.save()
        user.user_permissions.set(
            Permission.objects.filter(content_type__app_label="users"),
        )
        client.force_login(user)
        return client

    def _edit(self, client, target, **extra):
        return client.post(
            reverse("admin:users_user_change", args=[target.pk]),
            {
                "username": target.username,
                "name": "Editado",
                "email": target.email,
                "is_active": "on",
                "date_joined_0": "01/01/2026",
                "date_joined_1": "10:00:00",
                **extra,
            },
        )

    def test_cannot_promote_anyone(self, staff_client, user, other_user):
        extra = {"is_superuser": "on", "is_staff": "on"}
        for target in (user, other_user):
            response = self._edit(staff_client, target, **extra)
            assert response.status_code == HTTPStatus.FOUND
            target.refresh_from_db()
            assert target.name == "Editado"
            assert not target.is_superuser
        assert not other_user.is_staff

    def test_cannot_touch_a_superadmin(self, staff_client, admin_user):
        old = admin_user.password
        assert self._edit(staff_client, admin_user).status_code == HTTPStatus.FORBIDDEN
        for name in ("auth_user_password_change", "users_user_delete"):
            url = reverse(f"admin:{name}", args=[admin_user.pk])
            data = {"password1": "Nova-senha-42", "password2": "Nova-senha-42"}
            response = staff_client.post(url, {**data, "post": "yes"})
            assert response.status_code == HTTPStatus.FORBIDDEN
        admin_user.refresh_from_db()
        assert admin_user.password == old

    def test_superadmin_still_can(self, admin_client, other_user):
        self._edit(admin_client, other_user, is_staff="on")
        other_user.refresh_from_db()
        assert other_user.is_staff
