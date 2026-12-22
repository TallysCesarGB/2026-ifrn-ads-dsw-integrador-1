import pytest
from django.contrib.auth import get_user_model

from accounts.models import Follow
from accounts.models import Profile

User = get_user_model()


@pytest.fixture
def third_user(db):
    u = User.objects.create_user(
        username="joao",
        email="joao@ifrn.edu.br",
        password="senha123456",
    )
    u.profile.display_name = "João"
    u.profile.save()
    return u


@pytest.fixture
def friends(user, other_user):
    """`user` e `other_user` se seguem (podem conversar mesmo com "só quem eu sigo")."""
    Follow.objects.create(follower=user, followed=other_user)
    Follow.objects.create(follower=other_user, followed=user)
    return user, other_user


def set_privacy(user, value):
    user.profile.message_privacy = value
    user.profile.save()


EVERYONE = Profile.MessagePrivacy.EVERYONE
FOLLOWING = Profile.MessagePrivacy.FOLLOWING
NOBODY = Profile.MessagePrivacy.NOBODY
