"""Configuração de produção pronta para um deploy estável (#150)."""

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from django.db import connection
from django.test import override_settings
from prometheus_client import REGISTRY

from tests.test_production_settings import _load_production_settings

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = yaml.safe_load((ROOT / "docker-compose.production.yml").read_text())
SERVICES = COMPOSE["services"]


class TestCompose:
    @pytest.mark.parametrize("name", sorted(SERVICES))
    def test_every_service_restarts(self, name):
        assert SERVICES[name]["restart"] == "unless-stopped"

    @pytest.mark.parametrize("name", sorted(SERVICES))
    def test_logs_are_rotated(self, name):
        assert SERVICES[name]["logging"]["options"]["max-size"]

    @pytest.mark.parametrize("name", ["django", "postgres", "redis"])
    def test_healthchecks(self, name):
        assert SERVICES[name]["healthcheck"]["test"]

    def test_django_waits_for_healthy_db_and_cache(self):
        depends = SERVICES["django"]["depends_on"]
        assert depends["postgres"]["condition"] == "service_healthy"
        assert depends["redis"]["condition"] == "service_healthy"

    def test_django_healthcheck_hits_healthz(self):
        assert "/healthz/" in " ".join(SERVICES["django"]["healthcheck"]["test"])


class TestNoExampleDomain:
    def test_traefik_routes_use_the_domain_variable(self):
        dynamic = (ROOT / "compose/production/traefik/dynamic.yml").read_text()
        assert "example.com" not in dynamic
        assert dynamic.count('{{ env "CINECLUB_DOMAIN" }}') >= 2
        static = (ROOT / "compose/production/traefik/traefik.yml").read_text()
        assert "filename: /etc/traefik/dynamic.yml" in static
        assert (
            "dynamic.yml"
            in (ROOT / "compose/production/traefik/Dockerfile").read_text()
        )

    def test_allowed_hosts_is_required(self):
        with pytest.raises(subprocess.CalledProcessError) as error:
            _load_production_settings(DJANGO_ALLOWED_HOSTS=None)
        assert "DJANGO_ALLOWED_HOSTS" in error.value.stderr


class TestGunicorn:
    def test_start_uses_the_config_file(self):
        start = (ROOT / "compose/production/django/start").read_text()
        assert "--config /app/config/gunicorn_conf.py" in start

    def test_workers_and_timeout_from_env(self, monkeypatch):
        monkeypatch.setenv("WEB_CONCURRENCY", "5")
        monkeypatch.setenv("GUNICORN_TIMEOUT", "45")
        conf: dict[str, Any] = {}
        exec((ROOT / "config/gunicorn_conf.py").read_text(), conf)  # noqa: S102
        assert conf["workers"] == 5
        assert conf["timeout"] == 45

    def test_default_workers_scale_with_cpus(self, monkeypatch):
        monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
        conf: dict[str, Any] = {}
        exec((ROOT / "config/gunicorn_conf.py").read_text(), conf)  # noqa: S102
        assert conf["workers"] >= 3

    def test_replacement_worker_inherits_the_metrics_slot(self):
        conf: dict[str, Any] = {}
        exec((ROOT / "config/gunicorn_conf.py").read_text(), conf)  # noqa: S102
        workers = [SimpleNamespace(age=age) for age in range(1, 5)]
        for worker in workers[:3]:
            conf["pre_fork"](None, worker)
        conf["child_exit"](None, workers[1])
        conf["pre_fork"](None, workers[3])
        assert [w.metrics_slot for w in workers] == [0, 1, 2, 1]

    def test_paths_with_tokens_stay_out_of_the_logs(self):
        conf: dict[str, Any] = {}
        exec((ROOT / "config/gunicorn_conf.py").read_text(), conf)  # noqa: S102
        assert conf["accesslog"] is None
        start = (ROOT / "compose/production/django/start-websocket").read_text()
        assert "--no-access-log" in start


def _settings_read_by(path):
    """Variáveis lidas por env(...) sem valor padrão (obrigatórias)."""
    source = (ROOT / path).read_text()
    return set(re.findall(r'env(?:\.\w+)?\(\s*"([A-Z_]+)"\s*\)', source))


class TestEnvExamples:
    @pytest.mark.parametrize("name", [".django", ".postgres", ".traefik"])
    def test_example_exists(self, name):
        assert (ROOT / ".envs/.production" / f"{name}.example").is_file()

    def test_required_django_vars_are_in_the_example(self):
        example = (ROOT / ".envs/.production/.django.example").read_text()
        for var in _settings_read_by("config/settings/production.py"):
            assert f"{var}=" in example, var

    def test_compose_env_files_have_examples(self):
        for service in SERVICES.values():
            for env_file in service.get("env_file", []):
                assert (ROOT / f"{env_file}.example").is_file(), env_file


@pytest.mark.django_db
class TestHealthz:
    def test_ok_even_with_unknown_host(self, client):
        response = client.get("/healthz/", HTTP_HOST="localhost:5000")
        assert response.status_code == 200
        assert response.content == b"ok"

    @override_settings(SECURE_SSL_REDIRECT=True)
    def test_not_redirected_to_https(self, client):
        assert client.get("/healthz/").status_code == 200

    def test_503_when_database_is_down(self, client, mocker):
        mocker.patch.object(
            connection,
            "ensure_connection",
            side_effect=Exception("down"),
        )
        assert client.get("/healthz/").status_code == 503


class TestProductionEmail:
    def test_without_smtp_logs_emails_and_skips_mail_admins(self):
        data = _load_production_settings(
            DJANGO_EMAIL_HOST="",
            DJANGO_ADMINS="eu@x.com",
        )
        assert data["email_backend"].endswith("console.EmailBackend")
        assert "mail_admins" not in data["request_handlers"]

    def test_with_smtp_and_admins_mails_errors(self):
        data = _load_production_settings(
            DJANGO_EMAIL_HOST="smtp.x.com",
            DJANGO_ADMINS="eu@x.com",
        )
        assert data["email_backend"].endswith("smtp.EmailBackend")
        assert data["request_handlers"] == ["mail_admins"]

    def test_api_docs_server_uses_the_domain(self):
        data = _load_production_settings()
        assert data["servers"] == ["https://cineclub.test"]


@pytest.mark.parametrize(
    "path",
    [".github/workflows/ci.yml", "README.md", "README.pt-BR.md"],
)
def test_copy_command_matches_dotfile_examples(path):
    """Os modelos começam com ponto: `*.example` não os encontra no bash, e o
    `cp` sem `-n` sobrescreveria um .django já preenchido no servidor."""
    text = (ROOT / path).read_text()
    assert ".envs/.production/*.example" not in text
    assert 'for f in .envs/.production/.*.example; do cp -n "$f"' in text


class TestMonitoringStack:
    DASHBOARD = ROOT / "compose/monitoring/grafana/dashboards/cineclub.json"
    ALERTS = ROOT / "compose/monitoring/prometheus/alerts.yml"

    @pytest.mark.parametrize("name", ["prometheus", "grafana"])
    def test_optional_and_closed_to_the_internet(self, name):
        assert SERVICES[name]["profiles"] == ["monitoring"]
        for port in SERVICES[name]["ports"]:
            assert port.startswith("127.0.0.1:")

    @pytest.mark.parametrize("path", [DASHBOARD, ALERTS])
    def test_queries_use_metrics_that_exist(self, path):
        """Renomear uma métrica deixaria o painel vazio e o alerta mudo."""
        exported = {
            sample.name for metric in REGISTRY.collect() for sample in metric.samples
        } | {metric.name for metric in REGISTRY.collect()}
        used = set(re.findall(r"cineclub_\w+", path.read_text()))
        assert used
        for name in used:
            base = re.sub(r"_(total|bucket|sum|count)$", "", name)
            assert base in exported, name
