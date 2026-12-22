from django.contrib import admin

from .models import Conversation
from .models import ConversationMember


class MemberInline(admin.TabularInline):
    model = ConversationMember
    extra = 0
    raw_id_fields = ["user"]
    readonly_fields = ["last_read_message_id", "cleared_before_id", "joined_at"]


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Só metadados: o conteúdo das mensagens privadas não aparece no admin
    (dado pessoal; LGPD, princípio da necessidade)."""

    list_display = ["id", "direct_key", "created_at", "last_message_at"]
    search_fields = ["members__user__username"]
    readonly_fields = ["direct_key", "created_at", "last_message_at"]
    exclude = ["last_message"]
    inlines = [MemberInline]
