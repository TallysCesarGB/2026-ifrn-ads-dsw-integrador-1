from django import forms

from posts.forms import MultilineCharField

from .models import MESSAGE_MAX_LENGTH


class ForumMessageForm(forms.Form):
    content = MultilineCharField(
        max_length=MESSAGE_MAX_LENGTH,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "O que você achou? Cuidado com spoilers!",
                "aria-label": "Sua mensagem",
            },
        ),
        error_messages={"required": "Escreva uma mensagem antes de publicar."},
    )
    parent = forms.IntegerField(required=False, widget=forms.HiddenInput)
