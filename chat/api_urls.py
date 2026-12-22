from django.urls import path

from . import api

urlpatterns = [
    path(
        "conversations/",
        api.ConversationListView.as_view(),
        name="api-conversations",
    ),
    path(
        "conversations/recipients/",
        api.RecipientsView.as_view(),
        name="api-conversation-recipients",
    ),
    path(
        "conversations/<int:conversation_id>/",
        api.ConversationDetailView.as_view(),
        name="api-conversation-detail",
    ),
    path(
        "conversations/<int:conversation_id>/messages/",
        api.MessageListView.as_view(),
        name="api-conversation-messages",
    ),
    path(
        "conversations/<int:conversation_id>/messages/<int:message_id>/",
        api.MessageDetailView.as_view(),
        name="api-conversation-message-detail",
    ),
    path(
        "conversations/<int:conversation_id>/read/",
        api.ConversationReadView.as_view(),
        name="api-conversation-read",
    ),
]
