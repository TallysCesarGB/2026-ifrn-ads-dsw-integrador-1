import pytest
from django.db.models.signals import post_save
from django.urls import reverse

from accounts.blocking import block_user
from accounts.models import Follow
from forum.models import ForumMessage
from notifications import services
from notifications.models import Notification
from posts.models import Comment
from posts.models import Like
from posts.models import Post
from posts.models import Recommendation

pytestmark = pytest.mark.django_db
Kind = Notification.Kind


@pytest.fixture
def post(user):
    return Post.objects.create(
        user=user,
        tmdb_id=603,
        media_type="movie",
        title="Matrix",
    )


def kinds(u):
    return list(Notification.objects.filter(recipient=u).values_list("kind", flat=True))


class TestGenerated:
    def test_like_then_unlike_withdraws(self, user, other_user, post):
        like = Like.objects.create(user=other_user, post=post)
        notification = Notification.objects.get()
        assert (notification.recipient, notification.actor, notification.kind) == (
            user,
            other_user,
            Kind.LIKE,
        )
        assert notification.get_absolute_url() == f"/posts/{post.pk}/"
        like.delete()
        assert not Notification.objects.exists()

    def test_relike_reuses_and_marks_unread_again(self, user, other_user, post):
        Like.objects.create(user=other_user, post=post)
        services.mark_read(user)
        Like.objects.filter(user=other_user).delete()
        Like.objects.create(user=other_user, post=post)
        assert Notification.objects.count() == 1
        assert services.unread_notifications_count(user.pk) == 1

    def test_own_actions_do_not_notify(self, user, post):
        Like.objects.create(user=user, post=post)
        Comment.objects.create(user=user, post=post, content="eu mesmo")
        assert not Notification.objects.exists()

    def test_comment_each_time_and_goes_with_the_comment(self, user, other_user, post):
        c1 = Comment.objects.create(user=other_user, post=post, content="Clássico!")
        Comment.objects.create(user=other_user, post=post, content="De novo")
        assert kinds(user) == [Kind.COMMENT, Kind.COMMENT]
        notification = Notification.objects.get(comment=c1)
        assert notification.get_absolute_url() == f"/posts/{post.pk}/?comentarios=1"
        c1.delete()
        assert Notification.objects.count() == 1

    def test_follow_and_unfollow(self, user, other_user):
        follow = Follow.objects.create(follower=other_user, followed=user)
        notification = Notification.objects.get()
        assert notification.kind == Kind.FOLLOW
        assert notification.get_absolute_url() == "/accounts/perfil/maria/"
        follow.delete()
        assert not Notification.objects.exists()

    def test_recommendation(self, user, other_user, post):
        rec = Recommendation.objects.create(
            original_post=post,
            recommended_by=other_user,
        )
        assert kinds(user) == [Kind.RECOMMEND]
        rec.delete()
        assert kinds(user) == []

    def test_forum_reply_notifies_the_parent_author_only(self, user, other_user):
        parent = ForumMessage.objects.create(
            user=user,
            tmdb_id=603,
            media_type="movie",
            content="?",
        )
        assert not Notification.objects.exists()
        reply = ForumMessage.objects.create(
            user=other_user,
            tmdb_id=603,
            media_type="movie",
            parent=parent,
            content="Concordo",
        )
        notification = Notification.objects.get()
        assert notification.kind == Kind.FORUM_REPLY
        assert notification.get_absolute_url().endswith(f"#mensagem-{reply.pk}")

    def test_fixture_loading_does_not_notify(self, user, other_user, post):
        like = Like(user=other_user, post=post)
        Like.objects.bulk_create([like])
        like = Like.objects.get()
        post_save.send(sender=Like, instance=like, created=True, raw=True)
        assert not Notification.objects.exists()

    def test_blocked_users_do_not_notify_and_old_ones_are_hidden(
        self,
        user,
        other_user,
        post,
    ):
        Like.objects.create(user=other_user, post=post)
        block_user(user, other_user)
        Comment.objects.create(user=other_user, post=post, content="oi")
        assert Notification.objects.filter(kind=Kind.COMMENT).count() == 0
        assert list(services.for_user(user)) == []


class TestApi:
    def test_list_unread_and_mark_read(self, api_client, user, other_user, post):
        Like.objects.create(user=other_user, post=post)
        Follow.objects.create(follower=other_user, followed=user)
        api_client.force_authenticate(user)
        data = api_client.get(reverse("api-notifications")).data
        assert data["count"] == 2
        first = data["results"][0]
        assert first["kind"] == "follow"
        assert first["actor"]["username"] == "maria"
        assert first["text"] == "começou a seguir você"
        unread = api_client.get(reverse("api-notifications-unread")).data
        assert unread == {"notifications": 2, "messages": 0}
        api_client.post(
            reverse("api-notifications-read"),
            {"ids": [first["id"]]},
            format="json",
        )
        assert services.unread_notifications_count(user.pk) == 1
        response = api_client.post(reverse("api-notifications-read"), {}, format="json")
        assert response.data == {"updated": 1}

    def test_cannot_touch_someone_elses(self, api_client, user, other_user, post):
        Like.objects.create(user=other_user, post=post)
        notification = Notification.objects.get()
        api_client.force_authenticate(other_user)
        assert api_client.get(reverse("api-notifications")).data["count"] == 0
        api_client.post(
            reverse("api-notifications-read"),
            {"ids": [notification.pk]},
            format="json",
        )
        notification.refresh_from_db()
        assert notification.read_at is None

    def test_requires_login(self, api_client):
        assert api_client.get(reverse("api-notifications")).status_code == 401


class TestPage:
    def test_lists_and_marks_seen_as_read(self, auth_client, user, other_user, post):
        Comment.objects.create(user=other_user, post=post, content="Que filme <script>")
        response = auth_client.get(reverse("notifications:list"))
        html = response.content.decode()
        assert "comentou na sua indicação" in html
        assert "Que filme &lt;script&gt;" in html
        assert 'class="notif-item unread"' in html
        assert services.unread_notifications_count(user.pk) == 0

    def test_forum_reply_snippet_and_paging(self, auth_client, user, other_user):
        parent = ForumMessage.objects.create(
            user=user,
            tmdb_id=603,
            media_type="movie",
            content="Qual o melhor?",
        )
        for i in range(31):
            ForumMessage.objects.create(
                user=other_user,
                tmdb_id=603,
                media_type="movie",
                parent=parent,
                content=f"Resposta {i}",
            )
        html = auth_client.get(reverse("notifications:list")).content.decode()
        assert "respondeu você no fórum" in html
        assert "Resposta 30" in html
        assert "Ver mais antigas" in html

    def test_empty(self, auth_client):
        assert (
            "Nenhuma notificação ainda"
            in auth_client.get(
                reverse("notifications:list"),
            ).content.decode()
        )

    def test_navbar_badge(self, auth_client, other_user, post):
        Like.objects.create(user=other_user, post=post)
        html = auth_client.get(reverse("posts:feed")).content.decode()
        assert "Notificações: 1 nova" in html


class TestPostDetail:
    def test_renders_card(self, auth_client, post):
        response = auth_client.get(reverse("posts:detail", kwargs={"post_id": post.pk}))
        assert response.status_code == 200
        assert f'data-post-id="{post.pk}"' in response.content.decode()

    def test_opens_comments_from_notification(self, auth_client, post):
        url = reverse("posts:detail", kwargs={"post_id": post.pk})
        html = auth_client.get(f"{url}?comentarios=1").content.decode()
        assert f'data-open-comments="{post.pk}"' in html

    def test_missing_is_404(self, auth_client):
        assert (
            auth_client.get(
                reverse("posts:detail", kwargs={"post_id": 999}),
            ).status_code
            == 404
        )
