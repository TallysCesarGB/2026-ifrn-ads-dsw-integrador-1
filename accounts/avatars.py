"""Validação e processamento do avatar do perfil (#106).

O arquivo enviado é recusado se passar de `AVATAR_MAX_BYTES` ou de
`AVATAR_MAX_SOURCE_SIDE` pixels de lado (evita "bombas" de descompressão).
Se passar, vira um WebP quadrado de `AVATAR_SIZE` px com nome aleatório, sem
o nome original nem os metadados (EXIF) da foto.
"""

import hashlib
import re
import uuid
from html import escape
from io import BytesIO
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image
from PIL import ImageOps
from PIL import UnidentifiedImageError

AVATAR_MAX_BYTES = 2 * 1024 * 1024
AVATAR_MAX_SOURCE_SIDE = 6000
AVATAR_SIZE = 400
AVATAR_WEBP_QUALITY = 85


def validate_avatar_size(upload):
    if upload.size > AVATAR_MAX_BYTES:
        limit_mb = AVATAR_MAX_BYTES // (1024 * 1024)
        msg = f"A foto pode ter no máximo {limit_mb} MB."
        raise ValidationError(msg)


def process_avatar(upload):
    """Recorta no centro, reduz para AVATAR_SIZE e converte para WebP.

    Devolve um ContentFile com nome `<uuid>.webp`, pronto para o ImageField.
    """
    validate_avatar_size(upload)
    upload.seek(0)
    try:
        with Image.open(upload) as original:
            width, height = original.size
            if max(width, height) > AVATAR_MAX_SOURCE_SIDE:
                msg = (
                    "A foto pode ter no máximo "
                    f"{AVATAR_MAX_SOURCE_SIDE}x{AVATAR_MAX_SOURCE_SIDE} pixels."
                )
                raise ValidationError(msg)
            # Foto de celular vem "deitada" com a rotação no EXIF.
            upright = ImageOps.exif_transpose(original)
            has_alpha = "A" in upright.getbands() or "transparency" in upright.info
            mode = "RGBA" if has_alpha else "RGB"
            square = ImageOps.fit(
                upright.convert(mode),
                (AVATAR_SIZE, AVATAR_SIZE),
                method=Image.Resampling.LANCZOS,
            )
            buffer = BytesIO()
            square.save(buffer, format="WEBP", quality=AVATAR_WEBP_QUALITY)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        msg = "Envie uma imagem válida (JPG, PNG, WebP ou GIF)."
        raise ValidationError(msg) from exc
    return ContentFile(buffer.getvalue(), name=f"{uuid.uuid4().hex}.webp")


def initials_avatar(name: str, seed: str | None = None) -> str:
    """Avatar padrão: SVG com as iniciais de `name`, como data URI (#152).

    Gerado aqui mesmo, sem serviço externo: o navegador não manda o nome de
    ninguém nem o IP de quem vê para terceiros. A cor vem de `seed` (ou do
    próprio nome), então a mesma pessoa tem sempre a mesma cor. Tudo é
    codificado com `quote(..., safe="")`: o resultado não tem aspas nem `<`
    e pode ir direto num atributo HTML ou numa string em JS."""
    words = [w for w in re.split(r"[\s._@+-]+", name or "") if w]
    initials = "".join(w[0] for w in words[:2]).upper() or "?"
    digest = hashlib.sha256((seed or name or "").encode()).digest()
    hue = int.from_bytes(digest[:2]) % 360
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" fill="hsl({hue},40%,30%)"/>'
        '<text x="32" y="32" dy=".35em" text-anchor="middle" '
        'font-family="Inter,Arial,sans-serif" font-size="26" font-weight="600" '
        f'fill="#f4efe3">{escape(initials)}</text></svg>'
    )
    return "data:image/svg+xml," + quote(svg, safe="")
