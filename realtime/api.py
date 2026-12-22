from drf_spectacular.utils import extend_schema
from drf_spectacular.utils import inline_serializer
from rest_framework import permissions
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .tickets import TICKET_TTL_SECONDS
from .tickets import issue_ticket


class RealtimeTicketView(APIView):
    """POST /api/v1/realtime/ticket/ — ticket de uso único (30 s) para abrir
    `wss://<host>/ws/?ticket=...` sem pôr o JWT na URL."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    @extend_schema(
        request=None,
        responses=inline_serializer(
            "RealtimeTicket",
            {
                "ticket": serializers.CharField(),
                "expires_in": serializers.IntegerField(),
            },
        ),
    )
    def post(self, request):
        return Response(
            {"ticket": issue_ticket(request.user.pk), "expires_in": TICKET_TTL_SECONDS},
            status=201,
        )
