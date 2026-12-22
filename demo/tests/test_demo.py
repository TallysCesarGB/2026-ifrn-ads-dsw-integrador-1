import io
import re

import pytest
from django.core.management import CommandError
from django.core.management import call_command
from django.db import connection

from audit.chain import verify_chain
from audit.models import AuditEvent
from demo import exporter
from demo import guard
from observability import panel
from observability.metrics import REGISTRY


@pytest.fixture
def demo_database(db, monkeypatch):
    monkeypatch.setattr(guard, "DATABASE", connection.settings_dict["NAME"])


@pytest.mark.django_db
@pytest.mark.parametrize("command", ["seed_monitoring_demo", "demo_tamper"])
def test_refuses_any_other_database(command):
    with pytest.raises(CommandError, match="cineclub_demo"):
        call_command(command)
    assert not AuditEvent.objects.exists()


def test_seed_and_tamper(demo_database):
    call_command("seed_monitoring_demo", stdout=io.StringIO())
    total = AuditEvent.objects.count()
    assert total > 3000
    assert verify_chain().ok
    call_command("seed_monitoring_demo", stdout=io.StringIO())
    assert AuditEvent.objects.count() == total

    charts = panel.activity(30)["charts"]
    assert all(chart.total for chart in charts)
    # Tudo aconteceu no passado, e nada do seed ficou registrado como "agora".
    times = AuditEvent.objects.order_by("id").values_list("created_at", flat=True)
    assert list(times) == sorted(times)

    call_command("demo_tamper", stdout=io.StringIO())
    assert "Conteúdo alterado" in verify_chain().problems[0]
    call_command("demo_tamper", "--undo", stdout=io.StringIO())
    assert verify_chain().ok


def test_fake_metrics_match_the_real_ones():
    real = {metric.name for metric in REGISTRY.collect()}
    now = exporter.EPOCH + 300 * exporter.DAY
    fake = {
        exporter.family_of(name)[0].removesuffix("_total")
        for samples in exporter.JOBS.values()
        for name, _, _ in samples(now)
    }
    assert fake == {name for name in real if name.startswith("cineclub_")}


def test_counters_never_go_down():
    start = exporter.EPOCH + 300 * exporter.DAY
    last: dict = {}
    for t in range(start, start + exporter.DAY, 600):
        for name, labels, value in exporter.JOBS["django"](t):
            if name.endswith("_in_progress"):
                continue
            key = (name, *labels.items())
            assert value >= last.get(key, 0), key
            last[key] = value


def test_history_is_openmetrics():
    out = io.StringIO()
    exporter.history(1, exporter.EPOCH + 1_000_000, out)
    text = out.getvalue()
    assert text.endswith("# EOF\n")
    assert re.search(r'^up\{job="websocket",.*\} 1 \d+$', text, re.MULTILINE)
