from typing import cast

from films import services as tmdb

from .models import Post

TITLE_MAX_LENGTH = Post._meta.get_field("title").max_length  # noqa: SLF001
POSTER_URL_MAX_LENGTH = cast(
    "int",
    Post._meta.get_field("poster_url").max_length,  # noqa: SLF001
)


def confirm_title(media_type, tmdb_id):
    """Título e pôster da TMDB para gravar na indicação (#44, #103), usados
    pelo site e pela API: os valores enviados pelo cliente não são gravados.

    Levanta `TMDBNotFoundError` se o título não existe e `TMDBError` se a TMDB
    não respondeu."""
    detail = tmdb.get_detail(media_type, tmdb_id)
    title = (detail.get("title") or "")[:TITLE_MAX_LENGTH]
    if not title:
        msg = f"TMDB sem título: /{media_type}/{tmdb_id}"
        raise tmdb.TMDBNotFoundError(msg)
    poster_url = detail.get("poster_url") or None
    if poster_url and len(poster_url) > POSTER_URL_MAX_LENGTH:
        poster_url = None
    return {"title": title, "poster_url": poster_url}
