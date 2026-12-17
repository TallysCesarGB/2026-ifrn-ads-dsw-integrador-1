from django.core.exceptions import ValidationError

TMDB_IMAGE_PREFIX = "https://image.tmdb.org/"


def validate_tmdb_image_url(value):
    """Aceita só pôsteres servidos pela TMDB: uma imagem de outro domínio
    no feed vazaria o IP de quem vê o post (pixel de rastreamento)."""
    if value and not value.startswith(TMDB_IMAGE_PREFIX):
        raise ValidationError(
            "O pôster precisa ser uma imagem da TMDB (%(prefix)s).",
            code="invalid_poster_domain",
            params={"prefix": TMDB_IMAGE_PREFIX},
        )
