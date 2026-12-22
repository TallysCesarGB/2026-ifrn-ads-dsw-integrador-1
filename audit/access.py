"""Quem pode ver a auditoria e o monitoramento."""


def is_superadmin(user) -> bool:
    """Só superusuário ativo. Não é uma permissão do Django de propósito: uma
    permissão poderia ser dada a um grupo ou funcionário pelo admin."""
    return user.is_active and user.is_superuser
