from django.urls import path

from . import api

urlpatterns = [
    path(
        "realtime/ticket/",
        api.RealtimeTicketView.as_view(),
        name="api-realtime-ticket",
    ),
]
