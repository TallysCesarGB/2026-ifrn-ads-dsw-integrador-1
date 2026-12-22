import uuid

import pytest
from django.urls import reverse

from accounts.blocking import block_user
from chat import services
from chat.models import MESSAGE_MAX_LENGTH
from chat.models import Message
from films import services as tmdb
from posts.models import Post

from .conftest import FOLLOWING
from .conftest import set_privacy

pytestmark = pytest.mark.django_db

CONVERSATIONS = reverse("api-conversations")


def messages_url(conversation_id):
    return reverse(
        "api-conversation-messages",
        kwargs={"conversation_id": conversation_id},
    )


@pytest.fixture
def client_for(api_client):
    def _login(u):
        api_client.force_authenticate(u)
        return api_client

    return _login


@pytest.fixture
def conversation(friends):
    conversation, _ = services.get_or_create_direct(*friends)
    return conversation


def test_requires_login(api_client):
    assert api_client.get(CONVERSATIONS).status_code == 401


class TestStart:
    def test_creates_once_then_returns_the_same(self, client_for, friends):
        user, _ = friends
        api = client_for(user)
        first = api.post(CONVERSATIONS, {"username": "@maria"}, format="json")
        again = api.post(CONVERSATIONS, {"username": "MARIA"}, format="json")
        assert first.status_code == 201
        assert again.status_code == 200
        assert first.data["id"] == again.data["id"]
        assert first.data["other"]["username"] == "maria"

    def test_privacy_refusal_is_403_with_reason(self, client_for, user, other_user):
        set_privacy(other_user, FOLLOWING)
        response = client_for(user).post(
            CONVERSATIONS,
            {"username": "maria"},
            format="json",
        )
        assert response.status_code == 403
        assert "só recebe mensagens" in response.data["detail"]

    def test_unknown_user_is_404(self, client_for, user):
        response = client_for(user).post(
            CONVERSATIONS,
            {"username": "ninguem"},
            format="json",
        )
        assert response.status_code == 404


class TestInbox:
    def test_lists_with_preview_and_unread(self, client_for, friends, conversation):
        user, other_user = friends
        services.send_message(
            services.membership(other_user, conversation.pk),
            content="oi!",
        )
        data = client_for(user).get(CONVERSATIONS).data
        assert data["count"] == 1
        item = data["results"][0]
        assert item["unread"] == 1
        assert item["last_message"]["preview"] == "oi!"
        assert item["other"]["username"] == "maria"

    def test_empty_conversations_are_not_listed(
        self,
        client_for,
        friends,
        conversation,
    ):
        assert client_for(friends[0]).get(CONVERSATIONS).data["count"] == 0

    def test_query_count_does_not_grow_with_conversations(
        self,
        client_for,
        user,
        django_assert_max_num_queries,
    ):
        from django.contrib.auth import get_user_model  # noqa: PLC0415

        user.profile.message_privacy = "everyone"
        user.profile.save()
        for i in range(8):
            sender = get_user_model().objects.create_user(
                f"pessoa{i}",
                password="x" * 12,
            )
            conv, _ = services.get_or_create_direct(sender, user)
            services.send_message(
                services.membership(sender, conv.pk),
                content=f"oi {i}",
            )
        api = client_for(user)
        with django_assert_max_num_queries(8):
            response = api.get(CONVERSATIONS)
        assert response.data["count"] == 8


class TestMessages:
    def test_send_text(self, client_for, friends, conversation):
        response = client_for(friends[0]).post(
            messages_url(conversation.pk),
            {"content": "Assiste Duna!"},
            format="json",
        )
        assert response.status_code == 201
        assert response.data["content"] == "Assiste Duna!"
        assert response.data["sender"]["username"] == "tallys"
        assert response.data["film"] is None

    def test_retry_with_same_client_id_returns_200_without_duplicating(
        self,
        client_for,
        friends,
        conversation,
    ):
        api = client_for(friends[0])
        body = {"content": "oi", "client_id": str(uuid.uuid4())}
        assert (
            api.post(messages_url(conversation.pk), body, format="json").status_code
            == 201
        )
        assert (
            api.post(messages_url(conversation.pk), body, format="json").status_code
            == 200
        )
        assert Message.objects.count() == 1

    def test_recommend_title_confirmed_on_tmdb(
        self,
        client_for,
        friends,
        conversation,
        mocker,
    ):
        confirm = mocker.patch(
            "chat.api.confirm_title",
            return_value={
                "title": "Duna",
                "poster_url": "https://image.tmdb.org/t/p/w500/d.jpg",
            },
        )
        response = client_for(friends[0]).post(
            messages_url(conversation.pk),
            {"tmdb_id": 438631, "media_type": "movie", "title": "Título falso"},
            format="json",
        )
        assert response.status_code == 201
        confirm.assert_called_once_with("movie", 438631)
        assert response.data["kind"] == "recommendation"
        assert response.data["film"]["title"] == "Duna"
        assert response.data["film"]["url"] == "/filmes/movie/438631/"

    def test_title_not_on_tmdb_is_400_and_tmdb_down_is_502(
        self,
        client_for,
        friends,
        conversation,
        mocker,
    ):
        api = client_for(friends[0])
        body = {"tmdb_id": 1, "media_type": "movie"}
        mocker.patch(
            "chat.api.confirm_title",
            side_effect=tmdb.TMDBNotFoundError("x"),
        )
        assert (
            api.post(messages_url(conversation.pk), body, format="json").status_code
            == 400
        )
        mocker.patch("chat.api.confirm_title", side_effect=tmdb.TMDBError("x"))
        assert (
            api.post(messages_url(conversation.pk), body, format="json").status_code
            == 502
        )

    def test_share_post(self, client_for, friends, conversation):
        user, other_user = friends
        post = Post.objects.create(
            user=other_user,
            tmdb_id=603,
            media_type="movie",
            title="Matrix",
        )
        response = client_for(user).post(
            messages_url(conversation.pk),
            {"post_id": post.pk, "content": "olha essa"},
            format="json",
        )
        assert response.status_code == 201
        assert response.data["kind"] == "post"
        assert response.data["post_url"] == f"/posts/{post.pk}/"

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"content": "   "},
            {"content": "x" * (MESSAGE_MAX_LENGTH + 1)},
            {"tmdb_id": 1},
            {"tmdb_id": 1, "media_type": "movie", "post_id": 1},
            {"post_id": 999999},
        ],
    )
    def test_invalid_bodies(self, client_for, friends, conversation, body):
        response = client_for(friends[0]).post(
            messages_url(conversation.pk),
            body,
            format="json",
        )
        assert response.status_code == 400

    def test_blocked_conversation_refuses_new_messages(
        self,
        client_for,
        friends,
        conversation,
    ):
        user, other_user = friends
        block_user(other_user, user)
        response = client_for(user).post(
            messages_url(conversation.pk),
            {"content": "oi"},
            format="json",
        )
        assert response.status_code == 403

    def test_pages_backwards_and_catches_up(self, client_for, friends, conversation):
        user, other_user = friends
        member = services.membership(user, conversation.pk)
        ids = [services.send_message(member, content=str(i))[0].pk for i in range(35)]
        api = client_for(other_user)
        latest = api.get(messages_url(conversation.pk)).data
        assert [m["id"] for m in latest["results"]] == ids[-30:]
        assert latest["has_more"] is True
        older = api.get(messages_url(conversation.pk), {"before": ids[-30]}).data
        assert [m["id"] for m in older["results"]] == ids[:5]
        assert older["has_more"] is False
        newer = api.get(messages_url(conversation.pk), {"after": ids[-3]}).data
        assert [m["id"] for m in newer["results"]] == ids[-2:]
        assert api.get(messages_url(conversation.pk), {"after": "x"}).status_code == 400

    def test_delete_own_message(self, client_for, friends, conversation):
        user, other_user = friends
        message, _ = services.send_message(
            services.membership(user, conversation.pk),
            content="ops",
        )
        url = reverse(
            "api-conversation-message-detail",
            kwargs={"conversation_id": conversation.pk, "message_id": message.pk},
        )
        assert client_for(other_user).delete(url).status_code == 403
        assert client_for(user).delete(url).status_code == 204
        data = (
            client_for(other_user).get(messages_url(conversation.pk)).data["results"][0]
        )
        assert data["is_removed"] is True
        assert data["content"] == ""


class TestReadAndHide:
    def test_read_marks_up_to_message(self, client_for, friends, conversation):
        user, other_user = friends
        message, _ = services.send_message(
            services.membership(other_user, conversation.pk),
            content="oi",
        )
        url = reverse(
            "api-conversation-read",
            kwargs={"conversation_id": conversation.pk},
        )
        response = client_for(user).post(url, {"message_id": message.pk}, format="json")
        assert response.data == {"message_id": message.pk}
        assert services.unread_conversations_count(user.pk) == 0

    def test_delete_conversation_hides_it_for_me_only(
        self,
        client_for,
        friends,
        conversation,
    ):
        user, other_user = friends
        services.send_message(services.membership(user, conversation.pk), content="oi")
        url = reverse(
            "api-conversation-detail",
            kwargs={"conversation_id": conversation.pk},
        )
        assert client_for(other_user).delete(url).status_code == 204
        assert client_for(other_user).get(CONVERSATIONS).data["count"] == 0
        assert client_for(user).get(CONVERSATIONS).data["count"] == 1


class TestOutsiders:
    """Quem não participa recebe 404 em tudo (nem sabe que a conversa existe)."""

    @pytest.mark.parametrize(
        ("method", "name", "extra"),
        [
            ("get", "api-conversation-detail", {}),
            ("delete", "api-conversation-detail", {}),
            ("get", "api-conversation-messages", {}),
            ("post", "api-conversation-messages", {}),
            ("post", "api-conversation-read", {}),
            ("delete", "api-conversation-message-detail", {"message_id": 1}),
        ],
    )
    def test_404(self, client_for, conversation, third_user, method, name, extra):  # noqa: PLR0913, PLR0917
        url = reverse(name, kwargs={"conversation_id": conversation.pk, **extra})
        response = getattr(client_for(third_user), method)(
            url,
            {"content": "x"},
            format="json",
        )
        assert response.status_code == 404


def test_recipients_endpoint(client_for, friends):
    data = (
        client_for(friends[0])
        .get(reverse("api-conversation-recipients"), {"q": "mar"})
        .data
    )
    assert [p["username"] for p in data] == ["maria"]
