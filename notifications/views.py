from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import render

from . import services

PAGE_SIZE = 30


@login_required
def notification_list(request):
    """Lista as notificações e marca como lidas as que a pessoa acabou de ver
    (o destaque de "nova" vale para esta visita)."""
    qs = services.for_user(request.user).select_related("comment")
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page", 1))
    notifications = list(page_obj.object_list)
    unread_ids = [n.pk for n in notifications if not n.is_read]
    if unread_ids:
        services.mark_read(request.user, unread_ids)
    return render(
        request,
        "notifications/list.html",
        {"notifications": notifications, "page_obj": page_obj},
    )
