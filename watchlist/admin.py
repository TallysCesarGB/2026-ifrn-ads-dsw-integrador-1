from django.contrib import admin

from .models import WatchlistItem


@admin.register(WatchlistItem)
class WatchlistItemAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "media_type", "created_at", "watched_at")
    search_fields = ("title", "user__username")
    list_filter = ("media_type", "created_at", "watched_at")
    raw_id_fields = ("user",)
