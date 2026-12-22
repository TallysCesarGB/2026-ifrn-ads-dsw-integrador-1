"""Gera e retira notificações a partir das ações, venham do site ou da API.

Sinais nos modelos (e não chamadas nas views) para não depender de cada
caminho lembrar de notificar: curtir pelo site e pela API dá no mesmo.
`raw=True` (loaddata de fixtures) não notifica.
"""

from django.db.models.signals import post_delete
from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import Follow
from forum.models import ForumMessage
from posts.models import Comment
from posts.models import Like
from posts.models import Recommendation

from .models import Notification
from .services import notify
from .services import withdraw

Kind = Notification.Kind


@receiver(post_save, sender=Like, dispatch_uid="notify_like")
def like_saved(sender, instance, created, **kwargs):
    if created and not kwargs.get("raw"):
        notify(instance.post.user, instance.user, Kind.LIKE, post=instance.post)


@receiver(post_delete, sender=Like, dispatch_uid="withdraw_like")
def like_deleted(sender, instance, **kwargs):
    withdraw(instance.user_id, Kind.LIKE, post_id=instance.post_id)


@receiver(post_save, sender=Recommendation, dispatch_uid="notify_recommend")
def recommendation_saved(sender, instance, created, **kwargs):
    if created and not kwargs.get("raw"):
        post = instance.original_post
        notify(post.user, instance.recommended_by, Kind.RECOMMEND, post=post)


@receiver(post_delete, sender=Recommendation, dispatch_uid="withdraw_recommend")
def recommendation_deleted(sender, instance, **kwargs):
    withdraw(
        instance.recommended_by_id,
        Kind.RECOMMEND,
        post_id=instance.original_post_id,
    )


@receiver(post_save, sender=Comment, dispatch_uid="notify_comment")
def comment_saved(sender, instance, created, **kwargs):
    if created and not kwargs.get("raw"):
        post = instance.post
        notify(post.user, instance.user, Kind.COMMENT, post=post, comment=instance)


@receiver(post_save, sender=Follow, dispatch_uid="notify_follow")
def follow_saved(sender, instance, created, **kwargs):
    if created and not kwargs.get("raw"):
        notify(instance.followed, instance.follower, Kind.FOLLOW)


@receiver(post_delete, sender=Follow, dispatch_uid="withdraw_follow")
def follow_deleted(sender, instance, **kwargs):
    withdraw(instance.follower_id, Kind.FOLLOW, recipient_id=instance.followed_id)


@receiver(post_save, sender=ForumMessage, dispatch_uid="notify_forum_reply")
def forum_message_saved(sender, instance, created, **kwargs):
    if created and not kwargs.get("raw") and instance.parent_id:
        notify(
            instance.parent.user,
            instance.user,
            Kind.FORUM_REPLY,
            forum_message=instance,
        )
