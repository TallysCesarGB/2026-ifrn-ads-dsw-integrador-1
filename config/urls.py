from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include
from django.urls import path
from django.views import defaults as default_views
from drf_spectacular.views import SpectacularAPIView
from drf_spectacular.views import SpectacularRedocView
from drf_spectacular.views import SpectacularSwaggerView

from accounts.api import ThrottledObtainAuthToken

urlpatterns = [
    # Django Admin, use {% url 'admin:index' %}
    path(settings.ADMIN_URL, admin.site.urls),
    # User management
    path("users/", include("cineclub.users.urls", namespace="users")),
    # allauth fica fora do caminho "accounts/", que agora é do CineClub
    path("allauth/", include("allauth.urls")),
    # Site do CineClub (Django Templates)
    path("", include("posts.urls")),
    path("accounts/", include("accounts.urls")),
    path("filmes/", include("films.urls")),
    path("avaliacoes/", include("ratings.urls")),
    # Media files
    *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
]

# API URLS
urlpatterns += [
    # API base url
    path("api/", include("config.api_router")),
    # DRF auth token
    path(
        "api/auth-token/",
        ThrottledObtainAuthToken.as_view(),
        name="obtain_auth_token",
    ),
    # API REST v1 do CineClub
    path("api/v1/auth/", include("accounts.api_urls")),
    path("api/v1/", include("accounts.user_api_urls")),
    path("api/v1/", include("posts.api_urls")),
    path("api/v1/", include("films.api_urls")),
    path("api/v1/", include("ratings.api_urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="api-schema"),
        name="api-docs",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="api-schema"),
        name="api-redoc",
    ),
]

if settings.DEBUG:
    # This allows the error pages to be debugged during development, just visit
    # these url in browser to see how these error pages look like.
    urlpatterns += [
        path(
            "400/",
            default_views.bad_request,
            kwargs={"exception": Exception("Bad Request!")},
        ),
        path(
            "403/",
            default_views.permission_denied,
            kwargs={"exception": Exception("Permission Denied")},
        ),
        path(
            "404/",
            default_views.page_not_found,
            kwargs={"exception": Exception("Page not Found")},
        ),
        path("500/", default_views.server_error),
    ]
    if "debug_toolbar" in settings.INSTALLED_APPS:
        import debug_toolbar

        urlpatterns = [
            path("__debug__/", include(debug_toolbar.urls)),
            *urlpatterns,
        ]
