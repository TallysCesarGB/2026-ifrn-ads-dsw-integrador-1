"""A trilha não muda, e qualquer mudança por fora é detectada."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from itertools import pairwise

import pytest
from django.contrib.auth.models import Permission
from django.core.management import CommandError
from django.core.management import call_command
from django.db import DatabaseError
from django.db import connection
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from audit.admin import csv_cell
from audit.chain import GENESIS_HASH
from audit.chain import seal_pending
from audit.chain import verify_chain
from audit.models import Action
from audit.models import AuditEvent
from audit.models import ImmutableEventError
from audit.retention import purge
from audit.services import record

pytestmark = pytest.mark.django_db

TRIGGER = "ALTER TABLE audit_auditevent {} TRIGGER audit_event_append_only"


@pytest.fixture
def chain():
    """Cinco eventos selados."""
    for i in range(5):
        record(Action.DATA_CREATED, details={"n": i})
    seal_pending()
    return list(AuditEvent.objects.order_by("sequence"))


def _tamper(sql, params=()):
    """Alguém com acesso de dono ao banco desliga o trigger e mexe."""
    with connection.cursor() as cursor:
        cursor.execute(TRIGGER.format("DISABLE"))
        cursor.execute(sql, params)
        cursor.execute(TRIGGER.format("ENABLE"))


class TestAppendOnly:
    def test_model_refuses_changes(self, chain):
        with pytest.raises(ImmutableEventError):
            chain[0].save()
        with pytest.raises(ImmutableEventError):
            chain[0].delete()

    def test_database_refuses_changes(self, chain):
        events = AuditEvent.objects.filter(pk=chain[0].pk)
        with pytest.raises(DatabaseError), transaction.atomic():
            events.update(actor_label="outra pessoa")
        with pytest.raises(DatabaseError), transaction.atomic():
            events.update(hash="0" * 64)
        with pytest.raises(DatabaseError), transaction.atomic():
            events.delete()
        assert verify_chain().ok

    def test_sealing_cannot_change_the_content(self):
        record(Action.DATA_CREATED)
        with pytest.raises(DatabaseError), transaction.atomic():
            AuditEvent.objects.update(sequence=1, actor_label="outra pessoa")


class TestChain:
    def test_links(self, chain):
        assert [e.sequence for e in chain] == [1, 2, 3, 4, 5]
        assert chain[0].previous_hash == GENESIS_HASH
        for previous, event in pairwise(chain):
            assert event.previous_hash == previous.hash
        report = verify_chain(expected_head=chain[-1].hash)
        assert report.ok
        assert report.checked == 5

    def test_seal_is_logged_as_an_external_anchor(self, chain, caplog):
        record(Action.LOGIN)
        with caplog.at_level("INFO", logger="cineclub.audit"):
            assert seal_pending() == 1
        assert AuditEvent.objects.get(sequence=6).hash in caplog.text

    def test_changed_content(self, chain):
        _tamper("UPDATE audit_auditevent SET actor_label='x' WHERE sequence=3")
        assert verify_chain().problems == ["Conteúdo alterado no evento 3."]

    def test_removed_from_the_middle(self, chain):
        _tamper("DELETE FROM audit_auditevent WHERE sequence=3")
        assert "Faltam eventos entre 2 e 4." in verify_chain().problems

    def test_removed_from_the_start(self, chain):
        _tamper("DELETE FROM audit_auditevent WHERE sequence=1")
        [problem] = verify_chain().problems
        assert "sem descarte registrado" in problem

    def test_removed_from_the_end_needs_the_external_head(self, chain):
        _tamper("DELETE FROM audit_auditevent WHERE sequence=5")
        assert verify_chain().ok
        assert not verify_chain(expected_head=chain[-1].hash).ok

    def test_another_key_does_not_validate(self, chain, settings):
        settings.AUDIT_HMAC_KEY = "outra"
        assert not verify_chain().ok

    def test_old_unsealed_event_is_a_problem(self):
        AuditEvent.objects.create(
            action=Action.LOGIN,
            created_at=timezone.now() - timedelta(hours=1),
        )
        assert verify_chain().problems == ["Há eventos antigos sem selo."]

    def test_one_seal_per_transaction(self, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            record(Action.LOGIN)
            record(Action.LOGOUT)
        assert len(callbacks) == 1
        assert not AuditEvent.objects.filter(sequence=None).exists()

    @pytest.mark.django_db(transaction=True)
    def test_simultaneous_writers_share_one_chain(self):
        def _write(_):
            try:
                for _ in range(5):
                    with transaction.atomic():
                        record(Action.LOGIN)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(_write, range(8)))
        report = verify_chain()
        assert report.ok
        assert (report.checked, report.pending) == (40, 0)


class TestRetention:
    def _age(self, sequences, days):
        """Refaz a cadeia com os primeiros eventos antigos."""
        old = timezone.now() - timedelta(days=days)
        for _ in range(sequences):
            AuditEvent.objects.create(action=Action.LOGIN, created_at=old)
        record(Action.LOGOUT)
        seal_pending()

    def test_purge_keeps_the_chain_valid(self):
        self._age(3, days=400)
        cutoff = timezone.now() - timedelta(days=184)
        assert purge(cutoff, dry_run=True) == 3
        assert purge(cutoff) == 3
        seal_pending()
        assert list(
            AuditEvent.objects.order_by("sequence").values_list("action", flat=True),
        ) == [Action.LOGOUT, Action.AUDIT_PURGED]
        assert verify_chain().ok

    def test_purge_does_not_leave_deletion_open(self):
        self._age(1, days=400)
        purge(timezone.now() - timedelta(days=184))
        with pytest.raises(DatabaseError), transaction.atomic():
            AuditEvent.objects.all().delete()

    def test_everything_expired(self):
        self._age(1, days=400)
        assert purge(timezone.now() + timedelta(minutes=1)) == 2
        seal_pending()
        assert verify_chain().ok

    def test_nothing_to_purge(self, chain):
        assert purge(timezone.now() - timedelta(days=1)) == 0


class TestCommands:
    def test_verify(self, chain):
        out = StringIO()
        call_command("audit_verify", stdout=out)
        assert "Cadeia íntegra" in out.getvalue()
        assert chain[-1].hash in out.getvalue()

    def test_verify_fails_when_tampered(self, chain):
        _tamper("UPDATE audit_auditevent SET ip='10.0.0.1' WHERE sequence=2")
        err = StringIO()
        with pytest.raises(CommandError):
            call_command("audit_verify", stdout=StringIO(), stderr=err)
        assert "evento 2" in err.getvalue()

    def test_purge(self, chain):
        out = StringIO()
        call_command("audit_purge", "--dry-run", stdout=out)
        assert "0 eventos seriam descartados" in out.getvalue()
        with pytest.raises(CommandError):
            call_command("audit_purge", "--days", "0")


class TestAdmin:
    def _export(self, client, events):
        return client.post(
            reverse("admin:audit_auditevent_changelist"),
            {"action": "export_csv", "_selected_action": [e.pk for e in events]},
        )

    def test_read_only(self, client, admin_user, chain):
        client.force_login(admin_user)
        changelist = reverse("admin:audit_auditevent_changelist")
        assert client.get(changelist).status_code == 200
        detail = reverse("admin:audit_auditevent_change", args=[chain[0].pk])
        assert client.get(detail).status_code == 200
        assert client.get(reverse("admin:audit_auditevent_add")).status_code == 403
        delete = reverse("admin:audit_auditevent_delete", args=[chain[0].pk])
        assert client.post(delete, {"post": "yes"}).status_code == 403
        assert "delete_selected" not in client.get(changelist).content.decode()

    def test_viewing_and_exporting_leave_a_trace(
        self,
        client,
        admin_user,
        chain,
        events,
    ):
        client.force_login(admin_user)
        client.get(reverse("admin:users_user_change", args=[admin_user.pk]))
        response = self._export(client, chain[:3])
        assert response["Content-Type"].startswith("text/csv")
        assert chain[0].hash in response.content.decode()
        [viewed] = events(Action.ADMIN_VIEWED)
        assert viewed.details == {
            "page": "users_user_change",
            "object_id": str(admin_user.pk),
        }
        assert events(Action.AUDIT_EXPORTED)[0].details == {"total": 3}

    def test_only_the_superadmin_sees_the_trail(self, client, user, chain):
        user.is_staff = True
        user.save()
        client.force_login(user)
        url = reverse("admin:audit_auditevent_changelist")
        assert client.get(url).status_code == 403
        # A permissão não existe: não há como liberar a trilha a um funcionário.
        assert not Permission.objects.filter(content_type__app_label="audit").exists()
        user.is_superuser = True
        user.save()
        assert client.get(url).status_code == 200

    @pytest.mark.parametrize(
        ("value", "cell"),
        [("=cmd()", "'=cmd()"), (None, ""), (7, "7"), ("Mozilla", "Mozilla")],
    )
    def test_csv_formula_is_neutralised(self, value, cell):
        assert csv_cell(value) == cell
