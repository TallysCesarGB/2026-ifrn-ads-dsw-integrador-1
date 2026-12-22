from django.urls import path

from . import views

app_name = "conversas"

urlpatterns = [
    path("", views.inbox, name="inbox"),
    path("<int:conversation_id>/", views.conversation_detail, name="detail"),
    path("com/<str:username>/", views.start_with, name="start"),
]
