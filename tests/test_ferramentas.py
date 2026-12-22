"""Ferramentas de qualidade sem divergência entre editor, pre-commit e CI (#156)."""

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PRE_COMMIT = yaml.safe_load((ROOT / ".pre-commit-config.yaml").read_text())
LOCK = tomllib.loads((ROOT / "uv.lock").read_text())
PYPROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())
CI = (ROOT / ".github/workflows/ci.yml").read_text()


def _locked_version(name):
    return next(p["version"] for p in LOCK["package"] if p["name"] == name)


def _hook_rev(repo_fragment):
    repo = next(r for r in PRE_COMMIT["repos"] if repo_fragment in r["repo"])
    return str(repo["rev"]).lstrip("v")


@pytest.mark.parametrize(
    ("repo", "package"),
    [
        ("astral-sh/ruff-pre-commit", "ruff"),
        ("djlint/djLint", "djlint"),
        ("adamchainz/django-upgrade", "django-upgrade"),
    ],
)
def test_pre_commit_matches_uv_lock(repo, package):
    """O hook roda a mesma versão que o `uv run` do editor e do CI."""
    assert _hook_rev(repo) == _locked_version(package)


def test_coverage_measures_every_app():
    apps = {
        p.parent.name for p in ROOT.glob("*/apps.py") if p.parent.name not in {"config"}
    }
    source = set(PYPROJECT["tool"]["coverage"]["run"]["source"])
    assert apps <= source, apps - source


def test_coverage_can_trace_templates():
    """Com o núcleo sysmon (padrão no 3.14), o plugin de templates não roda."""
    assert PYPROJECT["tool"]["coverage"]["run"]["core"] == "ctrace"
    assert PYPROJECT["tool"]["coverage"]["report"]["fail_under"] >= 90


def test_ci_runs_mypy_and_coverage():
    assert re.search(r"uv run mypy \.", CI)
    assert "coverage run -m pytest" in CI
    assert "coverage report" in CI


def test_ci_token_is_read_only_by_default():
    workflow = yaml.safe_load(CI)
    assert workflow["permissions"] == {"contents": "read"}


def test_ci_builds_no_unused_docs_image():
    assert "docker-compose.docs.yml" not in CI
