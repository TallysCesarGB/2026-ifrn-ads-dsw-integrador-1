from django import forms

from films import services as tmdb

from .models import POST_COMMENT_MAX_LENGTH
from .models import Comment
from .models import Post
from .services import POSTER_URL_MAX_LENGTH
from .services import TITLE_MAX_LENGTH
from .services import confirm_title
from .validators import validate_tmdb_image_url


class MultilineCharField(forms.CharField):
    """O navegador envia quebras de linha como CRLF, mas o `maxlength` conta
    cada uma como um caractere só. Normaliza antes de validar o tamanho."""

    def to_python(self, value):
        value = super().to_python(value)
        return value.replace("\r\n", "\n") if value else value


class NewPostForm(forms.Form):
    """Formulário de indicação — o filme escolhido é enviado como campos
    ocultos preenchidos via JS após a busca na TMDB (ver new_post.html).

    `title` e `poster_url` vindos do navegador são só validados: os valores
    gravados vêm da TMDB (`films.services.get_detail`, com cache), para que
    não seja possível publicar um filme com título/pôster de outro."""

    tmdb_id = forms.IntegerField(widget=forms.HiddenInput)
    media_type = forms.ChoiceField(
        choices=[("movie", "movie"), ("tv", "tv")],
        widget=forms.HiddenInput,
    )
    title = forms.CharField(max_length=TITLE_MAX_LENGTH, widget=forms.HiddenInput)
    poster_url = forms.URLField(
        required=False,
        max_length=POSTER_URL_MAX_LENGTH,
        validators=[validate_tmdb_image_url],
        widget=forms.HiddenInput,
    )
    comment = MultilineCharField(
        required=False,
        max_length=POST_COMMENT_MAX_LENGTH,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": "Por que você recomenda? Qual cena te marcou?",
            },
        ),
    )

    def clean(self):
        super().clean()
        cleaned = self.cleaned_data
        tmdb_id = cleaned.get("tmdb_id")
        media_type = cleaned.get("media_type")
        if self.errors or tmdb_id is None or media_type is None:
            return cleaned
        try:
            cleaned.update(confirm_title(media_type, tmdb_id))
        except tmdb.TMDBNotFoundError as exc:
            msg = "Filme/série não encontrado na TMDB."
            raise forms.ValidationError(msg, code="tmdb_not_found") from exc
        except tmdb.TMDBError as exc:
            msg = "Não foi possível confirmar o filme/série na TMDB."
            raise forms.ValidationError(msg, code="tmdb_unavailable") from exc
        return cleaned

    def save(self, user):
        data = self.cleaned_data
        return Post.objects.create(
            user=user,
            tmdb_id=data["tmdb_id"],
            media_type=data["media_type"],
            title=data["title"],
            poster_url=data.get("poster_url") or None,
            comment=data.get("comment", ""),
        )


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["content"]
        widgets = {
            "content": forms.TextInput(
                attrs={"placeholder": "Adicione um comentário…"},
            ),
        }
