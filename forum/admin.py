from django.contrib import admin

from .models import ForumMessage


@admin.register(ForumMessage)
class ForumMessageAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "content",
        "media_type",
        "tmdb_id",
        "is_removed",
        "created_at",
    )
    search_fields = ("content", "user__username")
    list_filter = ("media_type", "is_removed", "created_at")
    raw_id_fields = ("user", "parent")
