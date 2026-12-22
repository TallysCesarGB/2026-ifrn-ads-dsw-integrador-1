import pytest
from django.urls import reverse

from accounts.blocking import block_user
from conversas import services

pytestmark = pytest.mark.django_db


@pytest.fixture
def conversation(friends):
    user, other_user = friends
    conversation, _ = services.get_or_create_direct(user, other_user)
    services.send_message(
        services.membership(other_user, conversation.pk),
        content="Oi, <b>tudo</b>?",
    )
    return conversation


def test_inbox_lists_conversations(auth_client, conversation):
    html = auth_client.get(reverse("conversas:inbox")).content.decode()
    assert "Maria" in html
    assert "Oi, &lt;b&gt;tudo&lt;/b&gt;?" in html


def test_detail_renders_messages_and_marks_read(auth_client, user, conversation):
    assert services.unread_conversations_count(user.pk) == 1
    response = auth_client.get(conversation.get_absolute_url())
    html = response.content.decode()
    assert response.status_code == 200
    assert 'id="chatComposer"' in html
    assert "Oi, &lt;b&gt;tudo&lt;/b&gt;?" in html
    assert "<b>tudo</b>" not in html
    assert services.unread_conversations_count(user.pk) == 0


def test_detail_is_404_for_outsiders(client, conversation, django_user_model):
    outsider = django_user_model.objects.create_user("intruso", password="x" * 12)
    client.force_login(outsider)
    assert client.get(conversation.get_absolute_url()).status_code == 404


def test_blocked_conversation_has_no_composer(
    auth_client,
    user,
    other_user,
    conversation,
):
    block_user(other_user, user)
    html = auth_client.get(conversation.get_absolute_url()).content.decode()
    assert "chatComposer" not in html
    assert "Não é possível enviar mensagens" in html


def test_start_redirects_to_existing(auth_client, conversation):
    response = auth_client.get(reverse("conversas:start", kwargs={"username": "maria"}))
    assert response.status_code == 302
    assert response.url == conversation.get_absolute_url()


def test_start_shows_draft_without_creating(auth_client, friends):
    from conversas.models import Conversation  # noqa: PLC0415

    response = auth_client.get(reverse("conversas:start", kwargs={"username": "maria"}))
    assert response.status_code == 200
    assert "Comece a conversa com @maria" in response.content.decode()
    assert not Conversation.objects.exists()


def test_start_refused_goes_back_to_profile(auth_client, other_user):
    response = auth_client.get(
        reverse("conversas:start", kwargs={"username": "maria"}),
        follow=True,
    )
    assert response.redirect_chain[-1][0] == reverse(
        "accounts:profile",
        kwargs={"username": "maria"},
    )
    assert "só recebe mensagens de quem segue" in response.content.decode()


def test_navbar_shows_unread_messages(auth_client, conversation):
    html = auth_client.get(reverse("posts:feed")).content.decode()
    assert 'data-unread-badge="messages"' in html
    assert "1 conversa com mensagem nova" in html


def test_profile_message_button_follows_privacy(auth_client, user, other_user):
    url = reverse("accounts:profile", kwargs={"username": "maria"})
    start = reverse("conversas:start", kwargs={"username": "maria"})
    assert start not in auth_client.get(url).content.decode()
    other_user.profile.message_privacy = "everyone"
    other_user.profile.save()
    assert start in auth_client.get(url).content.decode()


def test_share_buttons_on_feed_and_film_page(auth_client, user, mocker):
    from posts.models import Post  # noqa: PLC0415

    Post.objects.create(user=user, tmdb_id=603, media_type="movie", title="Matrix")
    feed = auth_client.get(reverse("posts:feed")).content.decode()
    assert 'data-share-post="' in feed
    assert 'id="shareDialog"' in feed


def test_film_and_shared_post_cards(auth_client, user, other_user, conversation):
    from posts.models import Post  # noqa: PLC0415

    member = services.membership(other_user, conversation.pk)
    services.send_message(
        member,
        content="Vê esse",
        film={
            "tmdb_id": 1399,
            "media_type": "tv",
            "title": "Game of Thrones",
            "poster_url": "https://image.tmdb.org/t/p/w500/g.jpg",
        },
    )
    post = Post.objects.create(
        user=user,
        tmdb_id=603,
        media_type="movie",
        title="Matrix",
    )
    services.send_message(member, post=post)
    html = auth_client.get(conversation.get_absolute_url()).content.decode()
    assert "Indicou uma série" in html
    assert 'href="/filmes/tv/1399/"' in html
    assert "https://image.tmdb.org/t/p/w500/g.jpg" in html
    assert "Indicação compartilhada" in html
    assert f'href="/posts/{post.pk}/"' in html
