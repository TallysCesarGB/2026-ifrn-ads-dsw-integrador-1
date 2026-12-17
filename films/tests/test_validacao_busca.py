"""Regressão #100: validação do `type`/`q` da busca e do `media_type` na URL."""

from urllib.parse import urlencode

import pytest
from django.urls import NoReverseMatch
from django.urls import reverse

from films import services
from films.tests.test_views import FAKE_FILM

TIPOS_INVALIDOS = ["person", "../movie/550", "movie/550", "", "MOVIE", "collection"]


def _url(name, **params):
    return f"{reverse(name)}?{urlencode(params)}"


@pytest.mark.django_db
class TestBuscaAPI:
    @pytest.mark.parametrize("media_type", TIPOS_INVALIDOS)
    def test_type_invalido_responde_400_sem_chamar_a_tmdb(
        self,
        api_client,
        mocker,
        media_type,
    ):
        tmdb = mocker.patch("films.services._tmdb_get")
        response = api_client.get(
            _url("api-film-search", q="matrix", type=media_type),
        )
        assert response.status_code == 400
        assert "type" in response.data
        tmdb.assert_not_called()

    @pytest.mark.parametrize("media_type", services.SEARCH_TYPES)
    def test_types_validos_buscam(self, api_client, mocker, media_type):
        search = mocker.patch("films.services.search", return_value=[])
        response = api_client.get(
            _url("api-film-search", q="matrix", type=media_type),
        )
        assert response.status_code == 200
        search.assert_called_once_with("matrix", media_type)

    def test_q_acima_do_limite_responde_400(self, api_client, mocker):
        tmdb = mocker.patch("films.services._tmdb_get")
        q = "a" * (services.MAX_QUERY_LENGTH + 1)
        response = api_client.get(_url("api-film-search", q=q))
        assert response.status_code == 400
        assert "q" in response.data
        tmdb.assert_not_called()

    def test_q_no_limite_e_aceito(self, api_client, mocker):
        mocker.patch("films.services.search", return_value=[])
        q = "a" * services.MAX_QUERY_LENGTH
        response = api_client.get(_url("api-film-search", q=q))
        assert response.status_code == 200


@pytest.mark.django_db
class TestBuscaSite:
    @pytest.mark.parametrize("media_type", TIPOS_INVALIDOS)
    def test_type_invalido_responde_400_sem_chamar_a_tmdb(
        self,
        auth_client,
        mocker,
        media_type,
    ):
        tmdb = mocker.patch("films.services._tmdb_get")
        response = auth_client.get(
            _url("films:search_json", q="matrix", type=media_type),
        )
        assert response.status_code == 400
        assert "error" in response.json()
        tmdb.assert_not_called()

    def test_type_invalido_com_q_curto_tambem_responde_400(self, auth_client):
        response = auth_client.get(_url("films:search_json", q="m", type="person"))
        assert response.status_code == 400

    def test_q_curto_com_type_valido_continua_vazio(self, auth_client):
        response = auth_client.get(_url("films:search_json", q="m", type="movie"))
        assert response.status_code == 200
        assert response.json() == []

    def test_q_acima_do_limite_responde_400(self, auth_client, mocker):
        tmdb = mocker.patch("films.services._tmdb_get")
        q = "a" * (services.MAX_QUERY_LENGTH + 1)
        response = auth_client.get(_url("films:search_json", q=q))
        assert response.status_code == 400
        tmdb.assert_not_called()

    def test_campo_de_busca_tem_maxlength(self, auth_client):
        html = auth_client.get(reverse("posts:new_post")).content.decode()
        assert f'maxlength="{services.MAX_QUERY_LENGTH}"' in html


class TestBuscaServico:
    @pytest.mark.parametrize("media_type", TIPOS_INVALIDOS)
    def test_search_recusa_type_invalido(self, mocker, media_type):
        tmdb = mocker.patch("films.services._tmdb_get")
        with pytest.raises(ValueError, match="Tipo de busca inválido"):
            services.search("matrix", media_type)
        tmdb.assert_not_called()


@pytest.mark.django_db
class TestMediaTypeNaURL:
    def test_site_recusa_media_type_desconhecido(self, auth_client, mocker):
        detail = mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        url = reverse("films:detail", kwargs={"media_type": "movie", "tmdb_id": 603})
        response = auth_client.get(url.replace("/movie/", "/banana/"))
        assert response.status_code == 404
        detail.assert_not_called()

    @pytest.mark.parametrize("media_type", ["movie", "tv"])
    def test_site_aceita_movie_e_tv(self, auth_client, mocker, media_type):
        film = {**FAKE_FILM, "media_type": media_type}
        mocker.patch("films.services.get_detail", return_value=film)
        url = reverse(
            "films:detail",
            kwargs={"media_type": media_type, "tmdb_id": 603},
        )
        assert auth_client.get(url).status_code == 200

    @pytest.mark.parametrize("name", ["api-film-detail", "api-streaming"])
    def test_api_recusa_media_type_desconhecido(self, api_client, mocker, name):
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        mocker.patch("films.services.get_streaming")
        url = reverse(name, kwargs={"media_type": "movie", "tmdb_id": 603})
        response = api_client.get(url.replace("/movie/", "/banana/"))
        assert response.status_code == 404

    def test_reverse_nao_gera_url_com_media_type_desconhecido(self):
        with pytest.raises(NoReverseMatch):
            reverse("films:detail", kwargs={"media_type": "banana", "tmdb_id": 603})
