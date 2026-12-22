import uuid

import pytest

from accounts.blocking import block_user
from accounts.models import Follow
from chat import services
from chat.models import Conversation
from chat.models import Message
from posts.models import Post

from .conftest import EVERYONE
from .conftest import FOLLOWING
from .conftest import NOBODY
from .conftest import set_privacy

pytestmark = pytest.mark.django_db


def _member(user, conversation):
    return services.membership(user, conversation.pk)


def _refusal(sender, recipient) -> str:
    error = services.start_conversation_error(sender, recipient)
    assert error is not None
    return error


class TestWhoCanStart:
    def test_default_lets_anyone_start(self, user, other_user):
        assert other_user.profile.message_privacy == EVERYONE
        assert services.start_conversation_error(user, other_user) is None

    def test_following_requires_the_recipient_to_follow_you(self, user, other_user):
        set_privacy(other_user, FOLLOWING)
        assert "só recebe mensagens de quem segue" in _refusal(user, other_user)
        Follow.objects.create(follower=other_user, followed=user)
        assert services.start_conversation_error(user, other_user) is None

    def test_following_the_recipient_is_not_enough(self, user, other_user):
        set_privacy(other_user, FOLLOWING)
        Follow.objects.create(follower=user, followed=other_user)
        assert services.start_conversation_error(user, other_user)

    def test_everyone(self, user, other_user):
        set_privacy(other_user, EVERYONE)
        assert services.start_conversation_error(user, other_user) is None

    def test_nobody(self, friends):
        user, other_user = friends
        set_privacy(other_user, NOBODY)
        assert "não recebe mensagens" in _refusal(user, other_user)

    @pytest.mark.parametrize("blocker", ["sender", "recipient"])
    def test_block_in_either_direction(self, user, other_user, blocker):
        set_privacy(other_user, EVERYONE)
        if blocker == "sender":
            block_user(user, other_user)
        else:
            block_user(other_user, user)
        assert services.start_conversation_error(user, other_user)

    def test_self(self, user):
        assert services.start_conversation_error(user, user)

    def test_inactive_user(self, user, other_user):
        set_privacy(other_user, EVERYONE)
        other_user.is_active = False
        other_user.save()
        assert services.start_conversation_error(user, other_user)


class TestConversation:
    def test_one_conversation_per_pair_in_any_direction(self, friends):
        user, other_user = friends
        first, created = services.get_or_create_direct(user, other_user)
        again, created_again = services.get_or_create_direct(other_user, user)
        assert created
        assert not created_again
        assert first == again
        assert Conversation.objects.count() == 1
        assert first.members.count() == 2

    def test_refused_raises(self, user, other_user):
        set_privacy(other_user, NOBODY)
        with pytest.raises(services.MessagingError):
            services.get_or_create_direct(user, other_user)
        assert not Conversation.objects.exists()

    def test_existing_conversation_survives_privacy_change(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        set_privacy(other_user, NOBODY)
        assert services.get_or_create_direct(user, other_user)[0] == conversation

    def test_block_closes_existing_conversation(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        block_user(other_user, user)
        with pytest.raises(services.MessagingError):
            services.get_or_create_direct(user, other_user)
        with pytest.raises(services.MessagingError):
            services.send_message(_member(user, conversation), content="oi")


class TestSend:
    def test_text_updates_conversation_and_sender_read_marker(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        message, created = services.send_message(
            _member(user, conversation),
            content="  oi  ",
        )
        conversation.refresh_from_db()
        assert created
        assert message.content == "oi"
        assert conversation.last_message == message
        assert _member(user, conversation).last_read_message_id == message.pk
        assert _member(other_user, conversation).last_read_message_id == 0

    def test_empty_text_is_refused(self, friends):
        conversation, _ = services.get_or_create_direct(*friends)
        with pytest.raises(services.MessagingError):
            services.send_message(_member(friends[0], conversation), content="   ")

    def test_same_client_id_does_not_duplicate(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        client_id = uuid.uuid4()
        first, _ = services.send_message(
            _member(user, conversation),
            content="oi",
            client_id=client_id,
        )
        again, created = services.send_message(
            _member(user, conversation),
            content="oi",
            client_id=client_id,
        )
        assert first == again
        assert not created
        assert Message.objects.count() == 1

    def test_shared_post_keeps_a_copy_of_the_title(self, friends, other_user):
        user, _ = friends
        post = Post.objects.create(
            user=other_user,
            tmdb_id=603,
            media_type="movie",
            title="Matrix",
            poster_url="https://image.tmdb.org/t/p/w500/m.jpg",
        )
        conversation, _ = services.get_or_create_direct(user, other_user)
        message, _ = services.send_message(_member(user, conversation), post=post)
        post.delete()
        message.refresh_from_db()
        assert message.kind == Message.Kind.POST
        assert message.post is None
        assert (message.title, message.tmdb_id, message.media_type) == (
            "Matrix",
            603,
            "movie",
        )
        assert message.preview == "Indicou “Matrix”"

    def test_hidden_conversation_comes_back_with_a_new_message(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        old, _ = services.send_message(_member(user, conversation), content="antiga")
        services.hide_conversation(_member(other_user, conversation))
        assert not list(services.inbox(other_user))
        services.send_message(_member(user, conversation), content="nova")
        member = _member(other_user, conversation)
        assert [m.conversation_id for m in services.inbox(other_user)] == [
            conversation.pk,
        ]
        # O histórico de antes de apagar continua escondido para quem apagou.
        assert [m.content for m in services.visible_messages(member)] == ["nova"]
        assert old in services.visible_messages(_member(user, conversation))


class TestRead:
    def test_unread_counts_conversations_not_messages(self, friends, third_user):
        user, other_user = friends
        set_privacy(user, EVERYONE)
        a, _ = services.get_or_create_direct(other_user, user)
        b, _ = services.get_or_create_direct(third_user, user)
        services.send_message(_member(other_user, a), content="1")
        services.send_message(_member(other_user, a), content="2")
        services.send_message(_member(third_user, b), content="3")
        assert services.unread_conversations_count(user.pk) == 2
        assert services.unread_conversations_count(other_user.pk) == 0
        services.mark_read(_member(user, a))
        assert services.unread_conversations_count(user.pk) == 1

    def test_mark_read_never_goes_back_or_past_the_last_message(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        message, _ = services.send_message(_member(user, conversation), content="oi")
        member = _member(other_user, conversation)
        assert services.mark_read(member, message.pk + 100) == message.pk
        assert services.mark_read(_member(other_user, conversation), 1) == message.pk

    def test_removed_messages_do_not_count_as_unread(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        message, _ = services.send_message(_member(user, conversation), content="ops")
        services.remove_message(message, user)
        assert services.unread_conversations_count(other_user.pk) == 0


class TestRemove:
    def test_only_the_sender_and_text_is_erased(self, friends):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        message, _ = services.send_message(
            _member(user, conversation),
            content="segredo",
        )
        with pytest.raises(services.MessagingError):
            services.remove_message(message, other_user)
        services.remove_message(message, user)
        message.refresh_from_db()
        assert message.is_removed
        assert message.content == ""
        assert message.preview == "Mensagem apagada"


class TestTyping:
    def test_only_other_members_and_not_blocked(self, friends, third_user):
        user, other_user = friends
        conversation, _ = services.get_or_create_direct(user, other_user)
        assert services.typing_recipients(user.pk, conversation.pk) == [other_user.pk]
        assert services.typing_recipients(third_user.pk, conversation.pk) == []
        block_user(other_user, user)
        assert services.typing_recipients(user.pk, conversation.pk) == []


class TestRecipients:
    def test_followed_people_who_accept_and_recent_conversations(
        self,
        user,
        other_user,
        third_user,
    ):
        Follow.objects.create(follower=user, followed=other_user)
        Follow.objects.create(follower=user, followed=third_user)
        set_privacy(other_user, FOLLOWING)
        set_privacy(third_user, FOLLOWING)
        # Ninguém segue user de volta ("só quem eu sigo"): ficam de fora...
        assert services.recipients_for(user) == []
        set_privacy(third_user, EVERYONE)
        assert services.recipients_for(user) == [third_user]
        # ...até seguir de volta.
        Follow.objects.create(follower=other_user, followed=user)
        assert set(services.recipients_for(user)) == {other_user, third_user}
        assert services.recipients_for(user, "@joa") == [third_user]

    def test_existing_conversation_wins_over_privacy_and_comes_first(
        self,
        friends,
        third_user,
    ):
        user, other_user = friends
        Follow.objects.create(follower=user, followed=third_user)
        set_privacy(third_user, EVERYONE)
        conversation, _ = services.get_or_create_direct(user, other_user)
        services.send_message(_member(user, conversation), content="oi")
        set_privacy(other_user, NOBODY)
        assert services.recipients_for(user) == [other_user, third_user]

    def test_blocked_people_are_excluded(self, friends):
        user, other_user = friends
        block_user(user, other_user)
        assert services.recipients_for(user) == []
