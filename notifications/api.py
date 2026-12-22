from drf_spectacular.utils import extend_schema
from drf_spectacular.utils import inline_serializer
from rest_framework import generics
from rest_framework import permissions
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .serializers import NotificationSerializer


class NotificationListView(generics.ListAPIView):
    """GET /api/v1/notifications/ — mais recentes primeiro."""

    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return services.for_user(self.request.user).select_related("comment")


class UnreadCountSerializer(serializers.Serializer):
    notifications = serializers.IntegerField()
    messages = serializers.IntegerField()


class UnreadCountView(APIView):
    """GET /api/v1/notifications/unread/ — totais do sino e das mensagens."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = UnreadCountSerializer

    def get(self, request):
        from realtime.counts import unread_counts  # noqa: PLC0415

        return Response(unread_counts(request.user.pk))


class MarkReadSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        max_length=200,
        help_text="Sem `ids`, marca todas como lidas.",
    )


class MarkReadView(APIView):
    """POST /api/v1/notifications/read/ — marca como lidas."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "actions"

    @extend_schema(
        request=MarkReadSerializer,
        responses=inline_serializer(
            "MarkRead",
            {"updated": serializers.IntegerField()},
        ),
    )
    def post(self, request):
        serializer = MarkReadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = services.mark_read(request.user, serializer.validated_data.get("ids"))
        return Response({"updated": updated})
