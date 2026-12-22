from django.urls import path

from . import api

urlpatterns = [
    path(
        "notifications/",
        api.NotificationListView.as_view(),
        name="api-notifications",
    ),
    path(
        "notifications/unread/",
        api.UnreadCountView.as_view(),
        name="api-notifications-unread",
    ),
    path(
        "notifications/read/",
        api.MarkReadView.as_view(),
        name="api-notifications-read",
    ),
]
