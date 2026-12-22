import pytest

from audit.models import AuditEvent


@pytest.fixture
def events(db):
    """Eventos gravados, do mais antigo para o mais novo, por ação."""

    def _events(action=None):
        qs = AuditEvent.objects.order_by("id")
        return list(qs.filter(action=action) if action else qs)

    return _events


@pytest.fixture
def admin_user(django_user_model):
    return django_user_model.objects.create_superuser(
        username="chefe",
        email="chefe@ifrn.edu.br",
        password="senha123456",
    )
