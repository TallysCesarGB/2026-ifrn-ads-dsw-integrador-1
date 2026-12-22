from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from rest_framework_simplejwt.views import TokenVerifyView

from . import api

urlpatterns = [
    path("register/", api.RegisterView.as_view(), name="api-register"),
    path("token/", api.LoginView.as_view(), name="api-token-obtain"),
    path("token/refresh/", TokenRefreshView.as_view(), name="api-token-refresh"),
    path("token/verify/", TokenVerifyView.as_view(), name="api-token-verify"),
    path("logout/", api.LogoutView.as_view(), name="api-logout"),
    path("me/", api.MeView.as_view(), name="api-me"),
    path("password/", api.PasswordChangeView.as_view(), name="api-password-change"),
    path(
        "password/reset/",
        api.PasswordResetRequestView.as_view(),
        name="api-password-reset",
    ),
    path(
        "password/reset/confirm/",
        api.PasswordResetConfirmView.as_view(),
        name="api-password-reset-confirm",
    ),
    path("activate/", api.ActivateView.as_view(), name="api-activate"),
    path(
        "activate/resend/",
        api.ActivationResendView.as_view(),
        name="api-activate-resend",
    ),
    path("privacy/", api.MessagePrivacyView.as_view(), name="api-message-privacy"),
    path("activity/", api.ActivityView.as_view(), name="api-activity"),
]
