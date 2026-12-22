from unittest import mock

import pytest
from asgiref.sync import async_to_sync
from channels.layers import channel_layers
from channels.layers import get_channel_layer
from channels.routing import URLRouter
from channels.testing.websocket import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.urls import reverse

from accounts.models import Follow
from chat import services as chat_services
from realtime import publish
from realtime.auth import RealtimeAuthMiddlewareStack
from realtime.consumers import CLOSE_UNAUTHENTICATED
from realtime.consumers import UserConsumer
from realtime.routing import websocket_application
from realtime.routing import websocket_urlpatterns
from realtime.tickets import consume_ticket
from realtime.tickets import issue_ticket

pytestmark = pytest.mark.django_db
# Folga para CI lento (coverage deixa tudo mais devagar).
TIMEOUT = 5


@pytest.fixture(autouse=True)
def _fresh_layer():
    """O channel layer em memória guarda filas presas ao event loop; cada
    teste roda num loop novo."""
    channel_layers.backends.clear()
    yield
    channel_layers.backends.clear()


def run(coro_fn):
    return async_to_sync(coro_fn)()


def communicator(user, path="/ws/"):
    comm = WebsocketCommunicator(UserConsumer.as_asgi(), path)
    comm.scope["user"] = user
    return comm


class TestTickets:
    def test_single_use(self, user):
        ticket = issue_ticket(user.pk)
        assert consume_ticket(ticket) == user.pk
        assert consume_ticket(ticket) is None

    @pytest.mark.parametrize("ticket", ["", "x" * 101, "nao-existe"])
    def test_invalid(self, ticket):
        assert consume_ticket(ticket) is None

    def test_api_issues_for_logged_in_users(self, api_client, user):
        url = reverse("api-realtime-ticket")
        assert api_client.post(url).status_code == 401
        api_client.force_authenticate(user)
        response = api_client.post(url)
        assert response.status_code == 201
        assert response.data["expires_in"] == 30
        assert consume_ticket(response.data["ticket"]) == user.pk


@pytest.mark.django_db(transaction=True)
class TestConsumer:
    def test_anonymous_is_closed_with_4401(self):
        async def scenario():
            comm = communicator(AnonymousUser())
            connected, _ = await comm.connect(timeout=TIMEOUT)
            assert connected
            closed = await comm.receive_output(timeout=TIMEOUT)
            assert closed == {"type": "websocket.close", "code": CLOSE_UNAUTHENTICATED}

        run(scenario)

    def test_hello_ping_and_events_for_this_user_only(self, user, other_user):
        async def scenario():
            mine = communicator(user)
            theirs = communicator(other_user)
            assert (await mine.connect(timeout=TIMEOUT))[0]
            assert (await theirs.connect(timeout=TIMEOUT))[0]
            hello = await mine.receive_json_from(timeout=TIMEOUT)
            assert hello == {
                "type": "hello",
                "unread": {"notifications": 0, "messages": 0},
            }
            await theirs.receive_json_from(timeout=TIMEOUT)

            await mine.send_json_to({"type": "ping"})
            assert await mine.receive_json_from(timeout=TIMEOUT) == {"type": "pong"}

            await get_channel_layer().group_send(
                publish.user_group(user.pk),
                {"type": publish.EVENT_HANDLER, "payload": {"type": "teste", "n": 1}},
            )
            assert await mine.receive_json_from(timeout=TIMEOUT) == {
                "type": "teste",
                "n": 1,
            }
            assert await theirs.receive_nothing(timeout=0.2)
            await mine.disconnect()
            await theirs.disconnect()

        run(scenario)

    def test_typing_reaches_the_other_member_once_per_interval(self, user, other_user):
        Follow.objects.create(follower=other_user, followed=user)
        conversation, _ = chat_services.get_or_create_direct(user, other_user)

        async def scenario():
            sender = communicator(user)
            receiver = communicator(other_user)
            await sender.connect(timeout=TIMEOUT)
            await receiver.connect(timeout=TIMEOUT)
            await sender.receive_json_from(timeout=TIMEOUT)
            await receiver.receive_json_from(timeout=TIMEOUT)

            await sender.send_json_to(
                {"type": "typing", "conversation": conversation.pk},
            )
            event = await receiver.receive_json_from(timeout=TIMEOUT)
            assert event == {
                "type": "typing",
                "conversation": conversation.pk,
                "user": "tallys",
            }
            # Repetido logo em seguida: ignorado (limite por conversa).
            await sender.send_json_to(
                {"type": "typing", "conversation": conversation.pk},
            )
            assert await receiver.receive_nothing(timeout=0.2)
            # Conversa da qual não participa / lixo: ignorados sem derrubar.
            await receiver.send_json_to({"type": "typing", "conversation": 999999})
            await receiver.send_json_to(["lixo"])
            await receiver.send_json_to({"type": "typing", "conversation": "1"})
            assert await sender.receive_nothing(timeout=0.2)
            await sender.disconnect()
            await receiver.disconnect()

        run(scenario)


@pytest.mark.django_db(transaction=True)
class TestAuthMiddleware:
    def _app(self):
        return RealtimeAuthMiddlewareStack(URLRouter(websocket_urlpatterns))

    def test_ticket_in_query_string_authenticates_once(self, user):
        ticket = issue_ticket(user.pk)

        async def scenario():
            comm = WebsocketCommunicator(self._app(), f"/ws/?ticket={ticket}")
            assert (await comm.connect(timeout=TIMEOUT))[0]
            assert (await comm.receive_json_from(timeout=TIMEOUT))["type"] == "hello"
            await comm.disconnect()
            again = WebsocketCommunicator(self._app(), f"/ws/?ticket={ticket}")
            await again.connect(timeout=TIMEOUT)
            closed = await again.receive_output(timeout=TIMEOUT)
            assert closed["code"] == CLOSE_UNAUTHENTICATED

        run(scenario)

    def test_foreign_origin_is_rejected(self, user, settings):
        settings.ALLOWED_HOSTS = ["cineclub.test"]
        application = websocket_application()
        ticket = issue_ticket(user.pk)

        async def scenario():
            evil = WebsocketCommunicator(
                application,
                f"/ws/?ticket={ticket}",
                headers=[
                    (b"origin", b"https://evil.example"),
                    (b"host", b"cineclub.test"),
                ],
            )
            connected, _ = await evil.connect(timeout=TIMEOUT)
            assert not connected
            ok = WebsocketCommunicator(
                application,
                f"/ws/?ticket={ticket}",
                headers=[
                    (b"origin", b"https://cineclub.test"),
                    (b"host", b"cineclub.test"),
                ],
            )
            assert (await ok.connect(timeout=TIMEOUT))[0]
            await ok.disconnect()

        run(scenario)


def test_asgi_app_serves_http_and_guarded_websocket():
    from channels.security.websocket import OriginValidator  # noqa: PLC0415

    from config.asgi import application  # noqa: PLC0415

    assert set(application.application_mapping) == {"http", "websocket"}
    assert isinstance(application.application_mapping["websocket"], OriginValidator)


class TestPublish:
    def test_sent_only_after_commit_with_per_user_payload(
        self,
        user,
        other_user,
        django_capture_on_commit_callbacks,
    ):
        sent = []

        async def fake_group_send(group, message):
            sent.append((group, message))

        layer = mock.Mock(group_send=fake_group_send)
        with mock.patch("realtime.publish.get_channel_layer", return_value=layer):
            with django_capture_on_commit_callbacks(execute=True) as callbacks:
                publish.send_to_users(
                    [other_user.pk, user.pk, user.pk],
                    lambda uid: {"to": uid},
                )
                assert sent == []
            assert len(callbacks) == 1
        assert sent == [
            (f"user.{user.pk}", {"type": "realtime.event", "payload": {"to": user.pk}}),
            (
                f"user.{other_user.pk}",
                {"type": "realtime.event", "payload": {"to": other_user.pk}},
            ),
        ]

    def test_redis_failure_does_not_break_the_request(
        self,
        user,
        django_capture_on_commit_callbacks,
        caplog,
    ):
        async def broken(*args):
            msg = "redis fora"
            raise ConnectionError(msg)

        layer = mock.Mock(group_send=broken)
        with (
            mock.patch("realtime.publish.get_channel_layer", return_value=layer),
            django_capture_on_commit_callbacks(execute=True),
        ):
            publish.send_to_users([user.pk], {"type": "x"})
        assert "Falha ao publicar" in caplog.text

    def test_empty_recipients_schedule_nothing(
        self,
        django_capture_on_commit_callbacks,
    ):
        with django_capture_on_commit_callbacks() as callbacks:
            publish.send_to_users([], {"type": "x"})
        assert callbacks == []

    @pytest.mark.django_db(transaction=True)
    def test_chat_message_reaches_both_members_end_to_end(
        self,
        user,
        other_user,
        django_capture_on_commit_callbacks,
    ):
        Follow.objects.create(follower=other_user, followed=user)
        conversation, _ = chat_services.get_or_create_direct(user, other_user)
        member = chat_services.membership(user, conversation.pk)

        async def scenario():
            receiver = communicator(other_user)
            await receiver.connect(timeout=TIMEOUT)
            await receiver.receive_json_from(timeout=TIMEOUT)

            def send():
                with django_capture_on_commit_callbacks(execute=True):
                    chat_services.send_message(member, content="Assiste Duna!")

            from channels.db import database_sync_to_async  # noqa: PLC0415

            await database_sync_to_async(send)()
            event = await receiver.receive_json_from(timeout=TIMEOUT)
            assert event["type"] == "message"
            assert event["conversation"] == conversation.pk
            assert event["message"]["content"] == "Assiste Duna!"
            assert event["message"]["sender"]["username"] == "tallys"
            assert event["unread"] == {"messages": 1}
            await receiver.disconnect()

        run(scenario)
