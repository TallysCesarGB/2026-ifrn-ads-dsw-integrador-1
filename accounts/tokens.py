"""Revogação dos refresh tokens JWT de um usuário (#151).

Usado quando a senha muda ou a conta é excluída: os refresh tokens já
emitidos (em outros aparelhos, por exemplo) deixam de renovar o acesso. Os
access tokens vencem sozinhos em poucos minutos e, com a conta excluída,
o `JWTAuthentication` já não encontra o usuário.
"""

from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken


def revoke_refresh_tokens(user):
    pending = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in pending],
        ignore_conflicts=True,
    )
