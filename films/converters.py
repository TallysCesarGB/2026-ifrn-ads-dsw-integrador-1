from django.urls import register_converter


class MediaTypeConverter:
    """Aceita só os tipos que a TMDB e o app usam na URL de um título (#100).

    Sem ele, `/filmes/banana/603/` respondia igual a `/filmes/movie/603/`.
    """

    regex = "movie|tv"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return value


register_converter(MediaTypeConverter, "media_type")
