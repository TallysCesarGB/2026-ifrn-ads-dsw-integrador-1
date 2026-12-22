"""O que vira evento, com quais dados, em cada caminho (site, API, admin)."""

import json

import pytest
from django.contrib.auth.models import Group
from django.db import transaction
from django.urls import reverse
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.blocking import block_user
from accounts.models import Follow
from audit.context import client_ip
from audit.models import Action
from audit.models import AuditEvent
from audit.models import Channel
from audit.models import Outcome
from audit.services import mask_email
from posts.models import Comment
from posts.models import Post

pytestmark = pytest.mark.django_db

PASSWORD = "senha123456"  # noqa: S105


def _login(client, email, password):
    return client.post(
        reverse("accounts:login"),
        {"mode": "login", "username": email, "password": password},
        headers={"user-agent": "Firefox"},
    )


class TestAuthentication:
    def test_site_login_and_logout(self, client, user, events):
        response = _login(client, user.email, PASSWORD)
        client.post(reverse("accounts:logout"))
        login, logout = events(Action.LOGIN)[0], events(Action.LOGOUT)[0]
        assert login.actor_id == login.subject_id == user.pk
        assert login.channel == Channel.SITE
        assert login.ip == "127.0.0.1"
        assert login.user_agent == "Firefox"
        assert login.request_id == response["X-Request-ID"]
        # No fim do logout a requisição já é anônima; o autor não se perde.
        assert logout.actor_id == user.pk

    def test_site_login_failure(self, client, user, events):
        _login(client, user.email, "errada")
        [event] = events(Action.LOGIN_FAILED)
        assert event.outcome == Outcome.FAILURE
        assert event.actor_id is None
        assert event.subject_id == user.pk
        assert event.details == {"email": "t***@ifrn.edu.br"}

    def test_unknown_email_does_not_store_what_was_typed(self, client, db, events):
        _login(client, "minha-senha-secreta", "x")
        [event] = events(Action.LOGIN_FAILED)
        assert event.subject_id is None
        assert "secreta" not in json.dumps(event.details)

    @pytest.mark.django_db(transaction=True)
    def test_api_failure_survives_the_rollback(self, api_client, user, events):
        """O DRF desfaz a transação ao responder 401 (ATOMIC_REQUESTS)."""
        response = api_client.post(
            reverse("api-token-obtain"),
            {"email": user.email, "password": "errada"},
        )
        assert response.status_code == 401
        [event] = events(Action.LOGIN_FAILED)
        assert event.channel == Channel.API
        assert event.sequence is not None

    def test_api_login_and_logout(self, api_client, user, events):
        tokens = api_client.post(
            reverse("api-token-obtain"),
            {"email": user.email, "password": PASSWORD},
        ).json()
        response = api_client.post(
            reverse("api-logout"),
            {"refresh": tokens["refresh"]},
        )
        assert response.status_code == 200
        assert events(Action.LOGIN)[0].actor_id == user.pk
        assert events(Action.LOGOUT)[0].actor_id == user.pk

    def test_admin_login_failure_is_recorded_once(self, client, admin_user, events):
        client.post(
            reverse("admin:login"),
            {"username": admin_user.username, "password": "errada"},
        )
        [event] = events(Action.LOGIN_FAILED)
        assert event.channel == Channel.ADMIN
        assert event.subject_id == admin_user.pk

    def test_password_change(self, auth_client, user, events):
        auth_client.post(
            reverse("accounts:password_change"),
            {
                "old_password": PASSWORD,
                "new_password1": "outra-senha-9182",
                "new_password2": "outra-senha-9182",
            },
        )
        [event] = events(Action.PASSWORD_CHANGED)
        assert event.actor_id == user.pk
        assert "pbkdf2" not in json.dumps(event.details)

    def test_hash_upgrade_is_not_a_password_change(self, user, settings, events):
        settings.PASSWORD_HASHERS = [
            "django.contrib.auth.hashers.PBKDF2PasswordHasher",
            "django.contrib.auth.hashers.MD5PasswordHasher",
        ]
        user.refresh_from_db()
        assert user.check_password(PASSWORD)
        user.refresh_from_db()
        assert user.password.startswith("pbkdf2")
        assert not events(Action.PASSWORD_CHANGED)

    def test_password_reset_request(self, client, user, events):
        client.post(reverse("accounts:password_reset"), {"email": user.email})
        [event] = events(Action.PASSWORD_RESET_REQUESTED)
        assert event.subject_id == user.pk
        assert event.actor_id is None


class TestAccounts:
    def test_creation_makes_one_event(self, admin_user, events):
        [event] = events()
        assert event.action == Action.ACCOUNT_CREATED
        assert event.channel == Channel.SYSTEM
        assert admin_user.email not in json.dumps(event.details)

    def test_profile_texts_are_not_stored(self, auth_client, user, events):
        auth_client.post(
            user.profile.get_absolute_url(),
            {"display_name": "Novo nome", "bio": "texto pessoal"},
        )
        event = events(Action.ACCOUNT_UPDATED)[-1]
        assert event.details["changes"] == {
            "bio": "alterado",
            "display_name": "alterado",
        }

    def test_email_change_is_masked(self, user, events):
        user.email = "novo@gmail.com"
        user.save()
        event = events(Action.ACCOUNT_UPDATED)[-1]
        assert event.details["changes"]["email"] == [
            "t***@ifrn.edu.br",
            "n***@gmail.com",
        ]

    def test_promotion_is_a_permission_change(self, user, events):
        user.is_staff = True
        user.save(update_fields=["is_staff"])
        [event] = events(Action.PERMISSION_CHANGED)
        assert event.details["changes"] == {"is_staff": [False, True]}

    def test_group_membership(self, user, events):
        group = Group.objects.create(name="Moderação")
        user.groups.add(group)
        user.groups.clear()
        added, cleared = events(Action.PERMISSION_CHANGED)
        assert added.details == {
            "operation": "add",
            "items": ["Moderação"],
            "command": added.details["command"],
        }
        assert added.subject_id == user.pk
        assert cleared.details["operation"] == "clear"

    def test_deletion_keeps_the_author_and_skips_the_cascade(
        self,
        auth_client,
        user,
        post,
        events,
    ):
        user_id = user.pk
        auth_client.post(reverse("accounts:delete_account"), {"password": PASSWORD})
        [event] = events(Action.ACCOUNT_DELETED)
        assert event.actor_id == event.subject_id == user_id
        assert event.actor_label == "tallys"
        assert not Post.objects.exists()
        assert not events(Action.DATA_DELETED)

    def test_block(self, user, other_user, events):
        block_user(user, other_user)
        event = events(Action.ACCOUNT_UPDATED)[-1]
        assert event.subject_id == user.pk
        assert event.details["values"] == {"blocked": other_user.pk}


class TestContent:
    def test_comment_removed_by_the_post_owner(
        self,
        auth_client,
        user,
        other_user,
        post,
        events,
    ):
        comment = Comment.objects.create(user=other_user, post=post, content="segredo")
        auth_client.post(reverse("posts:delete_comment", args=[comment.pk]))
        [event] = events(Action.DATA_DELETED)
        assert event.actor_id == user.pk
        assert event.subject_id == other_user.pk
        everything = json.dumps(list(AuditEvent.objects.values()), default=str)
        assert "segredo" not in everything

    def test_unchanged_save_makes_no_event(self, post, events):
        before = len(events())
        post.save()
        assert len(events()) == before

    def test_everyday_actions_are_not_audited(self, user, other_user, events):
        before = len(events())
        Follow.objects.create(follower=user, followed=other_user).delete()
        assert len(events()) == before

    def test_everyday_models_are_audited_in_the_admin(
        self,
        client,
        admin_user,
        user,
        other_user,
        events,
    ):
        follows = [
            Follow.objects.create(follower=user, followed=other_user),
            Follow.objects.create(follower=other_user, followed=user),
        ]
        client.force_login(admin_user)
        client.post(
            reverse("admin:accounts_follow_changelist"),
            {
                "action": "delete_selected",
                "_selected_action": [f.pk for f in follows],
                "post": "yes",
            },
        )
        deleted = events(Action.DATA_DELETED)
        assert len(deleted) == 2
        assert {e.actor_id for e in deleted} == {admin_user.pk}

    def test_event_is_undone_with_the_action(self, user, events):
        before = len(events())

        def _create_and_fail():
            with transaction.atomic():
                Post.objects.create(user=user, tmdb_id=1, title="X")
                raise ValueError

        with pytest.raises(ValueError):  # noqa: PT011
            _create_and_fail()
        assert len(events()) == before


class TestRefusals:
    def test_forbidden_is_recorded_once_per_window(
        self,
        client,
        other_user,
        post,
        events,
    ):
        client.force_login(other_user)
        for _ in range(3):
            url = reverse("posts:delete_post", args=[post.pk])
            assert client.post(url).status_code == 403
        [event] = events(Action.ACCESS_DENIED)
        assert event.outcome == Outcome.DENIED
        assert event.actor_id == other_user.pk
        assert "<int:post_id>" in event.details["route"]

    def test_rate_limit(self, client, user, events):
        for _ in range(6):
            response = _login(client, user.email, "errada")
        assert response.status_code == 429
        assert len(events(Action.LIMIT_EXCEEDED)) == 1

    def test_failure_to_record_does_not_break_the_response(
        self,
        client,
        user,
        mocker,
        caplog,
    ):
        mocker.patch("audit.services._write", side_effect=RuntimeError("disco cheio"))
        assert _login(client, user.email, "errada").status_code == 200
        assert "Falha ao gravar eventos de auditoria" in caplog.text


class TestContext:
    def test_request_id_ignores_the_client_header(self, client, db):
        first = client.get("/", headers={"x-request-id": "forjado"})
        second = client.get("/")
        assert len(first["X-Request-ID"]) == 32
        assert first["X-Request-ID"] not in {"forjado", second["X-Request-ID"]}

    def test_invalid_forwarded_for_falls_back_to_the_connection(self, rf):
        request = rf.get("/", headers={"x-forwarded-for": "não é ip"})
        assert client_ip(request) == "127.0.0.1"

    def test_no_valid_address(self, rf):
        assert client_ip(rf.get("/", REMOTE_ADDR="")) is None

    def test_error_page_shows_the_request_id(self, client, mocker, settings):
        settings.DEBUG = False
        client.raise_request_exception = False
        mocker.patch("accounts.views.render", side_effect=RuntimeError)
        response = client.get(reverse("accounts:login"))
        assert response.status_code == 500
        assert response["X-Request-ID"] in response.content.decode()

    def test_error_page_survives_a_broken_template(self, client, mocker, settings):
        settings.DEBUG = False
        client.raise_request_exception = False
        mocker.patch("accounts.views.render", side_effect=RuntimeError)
        mocker.patch("audit.views.render_to_string", side_effect=ValueError)
        response = client.get(reverse("accounts:login"))
        assert response.status_code == 500
        assert response["X-Request-ID"] in response.content.decode()

    @pytest.mark.parametrize(
        ("email", "masked"),
        [
            ("Tallys@IFRN.edu.br", "t***@ifrn.edu.br"),
            ("sem-arroba", ""),
            ("@x.com", ""),
            ("", ""),
        ],
    )
    def test_mask_email(self, email, masked):
        assert mask_email(email) == masked


class TestActivityPage:
    def test_shows_own_activity_only(self, client, user, other_user):
        _login(client, user.email, PASSWORD)
        response = client.get(reverse("accounts:activity"))
        html = response.content.decode()
        assert "Entrou na conta" in html
        assert "Firefox" in html
        subjects = {e.subject_id for e in response.context["page_obj"]}
        assert subjects == {user.pk}

    def test_hides_who_moderated(self, client, admin_user, user, post):
        client.force_login(admin_user)
        client.post(reverse("admin:posts_post_delete", args=[post.pk]), {"post": "yes"})
        client.force_login(user)
        html = client.get(reverse("accounts:activity")).content.decode()
        assert "Registro excluído" in html
        assert "Equipe do CineClub" in html
        assert "chefe" not in html

    def test_pagination(self, auth_client, user):
        for i in range(30):
            user.email = f"a{i}@x.com"
            user.save()
        response = auth_client.get(reverse("accounts:activity"), {"page": 2})
        assert "2 de 2" in response.content.decode()

    def test_requires_login(self, client, db):
        assert client.get(reverse("accounts:activity")).status_code == 302

    def test_api(self, api_client, user, other_user):
        token = RefreshToken.for_user(user).access_token
        api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        data = api_client.get(reverse("api-activity")).json()
        assert [e["action"] for e in data["results"]] == [
            "account.updated",
            "account.created",
        ]
        assert data["results"][0]["author"] == "Sistema"

    def test_api_requires_login(self, api_client, db):
        assert api_client.get(reverse("api-activity")).status_code == 401
