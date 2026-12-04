import pytest


@pytest.fixture(autouse=True)
def tmdb_detail(mocker):
    """Avaliar confirma o título na TMDB (#101); os testes não usam a rede."""
    return mocker.patch("films.services.get_detail", return_value={"title": "Matrix"})
