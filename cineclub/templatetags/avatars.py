"""`{% load avatars %}`: avatar padrão com iniciais, sem serviço externo (#152)."""

from django import template

from accounts.avatars import initials_avatar as _initials_avatar

register = template.Library()


@register.filter
def initials_avatar(name):
    """`<img src="{{ actor.name|initials_avatar }}">`"""
    return _initials_avatar(str(name or ""))
