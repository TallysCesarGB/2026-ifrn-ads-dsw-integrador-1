from importlib import import_module

import pytest
from django.apps import apps

from accounts.models import Profile

migration = import_module("accounts.migrations.0004_message_privacy_everyone")


@pytest.mark.django_db
def test_migration_opens_messages_for_everyone_on_the_old_default(user, other_user):
    Profile.objects.filter(user=user).update(message_privacy="following")
    Profile.objects.filter(user=other_user).update(message_privacy="nobody")
    migration.open_messages(apps, None)
    assert Profile.objects.get(user=user).message_privacy == "everyone"
    # Quem escolheu "ninguém" continua assim.
    assert Profile.objects.get(user=other_user).message_privacy == "nobody"
