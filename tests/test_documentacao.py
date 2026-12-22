"""A documentação descreve o projeto real, sem sobras do template (#158)."""

import re
from pathlib import Path

import pytest
from django.urls import reverse

from ratings.models import MAX_SCORE
from ratings.models import MIN_SCORE

ROOT = Path(__file__).resolve().parent.parent
READMES = ["README.md", "README.pt-BR.md"]


@pytest.mark.parametrize(
    "path",
    [
        "docs/conf.py",
        "docs/index.rst",
        ".readthedocs.yml",
        "docker-compose.docs.yml",
        "compose/local/docs",
        "justfile",
        ".devcontainer/devcontainer.json",
        "merge_production_dotenvs_in_dotenv.py",
    ],
)
def test_template_leftovers_are_gone(path):
    assert not (ROOT / path).exists()


@pytest.mark.parametrize("path", READMES)
def test_readme_images_exist(path):
    text = (ROOT / path).read_text()
    images = re.findall(r"docs/images/[\w.-]+", text)
    assert images
    for image in images:
        assert (ROOT / image).is_file(), image


@pytest.mark.parametrize(
    ("path", "phrase"),
    [
        ("README.md", f"Ratings from {MIN_SCORE} to {MAX_SCORE}"),
        ("README.pt-BR.md", f"Notas de {MIN_SCORE} a {MAX_SCORE}"),
    ],
)
def test_readme_score_range_matches_the_model(path, phrase):
    assert phrase in (ROOT / path).read_text()


@pytest.mark.parametrize("path", READMES)
def test_readme_lists_post_and_comment_detail_endpoints(path):
    text = (ROOT / path).read_text()
    # IDs que não aparecem em mais nada da rota (o "1" de /v1/, por exemplo).
    post = reverse("api-post-detail", kwargs={"post_id": 987}).replace("987", "<id>")
    comment = (
        reverse(
            "api-post-comment-detail",
            kwargs={"post_id": 987, "comment_id": 654},
        )
        .replace("987", "<id>")
        .replace("654", "<comment_id>")
    )
    assert f"`GET/DELETE {post}`" in text
    assert f"`GET/DELETE {comment}`" in text


@pytest.mark.parametrize("path", READMES)
def test_readme_uses_only_make_shortcuts(path):
    text = (ROOT / path).read_text()
    assert "just pytest" not in text
    assert "justfile" not in text
    assert "Sphinx" not in text
