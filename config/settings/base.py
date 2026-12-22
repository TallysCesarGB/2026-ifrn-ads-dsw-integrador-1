# ruff: noqa: E501
"""Base settings to build other settings files upon."""

import os
from datetime import timedelta
from pathlib import Path

import environ
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
# cineclub/
APPS_DIR = BASE_DIR / "cineclub"
env = environ.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=False)
if READ_DOT_ENV_FILE:
    # OS environment variables take precedence over variables from .env
    env.read_env(str(BASE_DIR / ".env"))

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#debug
DEBUG = env.bool("DJANGO_DEBUG", False)
# Local time zone. Choices are
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# though not all of them may be available with every OS.
# In Windows, this must be set to your system time zone.
TIME_ZONE = "America/Fortaleza"
# https://docs.djangoproject.com/en/dev/ref/settings/\#language-code
LANGUAGE_CODE = "pt-br"
# https://docs.djangoproject.com/en/dev/ref/settings/\#languages
# Só português: sem isto o admin seguiria o idioma do navegador.
LANGUAGES = [("pt-br", "Português")]
# https://docs.djangoproject.com/en/dev/ref/settings/\#site-id
SITE_ID = 1
# https://docs.djangoproject.com/en/dev/ref/settings/\#use-i18n
USE_I18N = True
# https://docs.djangoproject.com/en/dev/ref/settings/\#use-tz
USE_TZ = True
# https://docs.djangoproject.com/en/dev/ref/settings/\#locale-paths
LOCALE_PATHS = [str(BASE_DIR / "locale")]

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#databases

if os.getenv("DATABASE_URL", default=None):
    DATABASES = {"default": env.db("DATABASE_URL")}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env.str("POSTGRES_DB"),
            "USER": env.str("POSTGRES_USER"),
            "PASSWORD": env.str("POSTGRES_PASSWORD"),
            "HOST": env.str("POSTGRES_HOST", default="postgres"),
            "PORT": env.str("POSTGRES_PORT", default="5432"),
        },
    }

DATABASES["default"]["ATOMIC_REQUESTS"] = True
# https://docs.djangoproject.com/en/stable/ref/settings/\#std:setting-DEFAULT_AUTO_FIELD

# URLS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#root-urlconf
ROOT_URLCONF = "config.urls"
# https://docs.djangoproject.com/en/dev/ref/settings/\#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"
# WebSocket (chat e notificações): servido pelo serviço ASGI à parte.
ASGI_APPLICATION = "config.asgi.application"

# APPS
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # Handy template tags
    "jazzmin",  # antes do admin: sobrescreve os templates dele
    "django.contrib.admin",
    "django.forms",
]
THIRD_PARTY_APPS = [
    "rest_framework",
    "corsheaders",
    "drf_spectacular",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
]

LOCAL_APPS = [
    "cineclub.users",
    # Apps do CineClub
    "accounts",
    "posts",
    "films",
    "ratings",
    "forum",
    "watchlist",
    "realtime",
    "notifications",
    "chat",
    "audit",
    "observability",
]
# https://docs.djangoproject.com/en/dev/ref/settings/\#installed-apps
INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# MIGRATIONS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#migration-modules
MIGRATION_MODULES = {"sites": "cineclub.contrib.sites.migrations"}

# AUTHENTICATION
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#authentication-backends
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
]
# https://docs.djangoproject.com/en/dev/ref/settings/\#auth-user-model
AUTH_USER_MODEL = "users.User"
# https://docs.djangoproject.com/en/dev/ref/settings/\#login-redirect-url
LOGIN_REDIRECT_URL = "posts:feed"
# https://docs.djangoproject.com/en/dev/ref/settings/\#login-url
LOGIN_URL = "accounts:login"
# https://docs.djangoproject.com/en/dev/ref/settings/\#logout-redirect-url
LOGOUT_REDIRECT_URL = "accounts:login"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#password-hashers
PASSWORD_HASHERS = [
    # https://docs.djangoproject.com/en/dev/topics/auth/passwords/\#using-argon2-with-django
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]
# https://docs.djangoproject.com/en/dev/ref/settings/\#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# MIDDLEWARE
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#middleware
MIDDLEWARE = [
    # Primeiro de todos: o healthcheck do Docker não passa por ALLOWED_HOSTS
    # nem pelo redirecionamento para HTTPS (#150).
    "config.health.HealthCheckMiddleware",
    "observability.middleware.MonitoringEndpointsMiddleware",
    # Logo no começo: tudo o que vem depois já tem request_id e contexto.
    "audit.middleware.AuditMiddleware",
    # Dentro da auditoria, para a linha de acesso já sair com o request_id.
    "observability.middleware.RequestMetricsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

# CONTENT SECURITY POLICY (#153)
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/csp/
# Os templates e o JS do site não têm scripts, handlers (onclick=...) nem
# estilos inline, então a política não precisa de 'unsafe-inline'. Começa em
# modo report-only (o navegador só avisa no console) porque o admin (Jazzmin)
# e o Swagger/Redoc ainda usam scripts inline; DJANGO_CSP_ENFORCE=True aplica.
CONTENT_SECURITY_POLICY: dict[str, list[str]] = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF, "https://fonts.googleapis.com"],
    "font-src": [CSP.SELF, "https://fonts.gstatic.com"],
    # data: para o avatar padrão com iniciais (#152); pôsteres e fotos da TMDB.
    "img-src": [CSP.SELF, "data:", "https://image.tmdb.org"],
    "frame-src": ["https://www.youtube-nocookie.com"],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "form-action": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
}
if env.bool("DJANGO_CSP_ENFORCE", default=False):
    SECURE_CSP = CONTENT_SECURITY_POLICY
else:
    SECURE_CSP_REPORT_ONLY = CONTENT_SECURITY_POLICY

# STATIC
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#static-root
STATIC_ROOT = str(BASE_DIR / "staticfiles")
# https://docs.djangoproject.com/en/dev/ref/settings/\#static-url
STATIC_URL = "/static/"
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/\#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [str(APPS_DIR / "static")]
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/\#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#media-root
MEDIA_ROOT = str(APPS_DIR / "media")
# https://docs.djangoproject.com/en/dev/ref/settings/\#media-url
MEDIA_URL = "/media/"

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#templates
TEMPLATES = [
    {
        # https://docs.djangoproject.com/en/dev/ref/settings/\#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # https://docs.djangoproject.com/en/dev/ref/settings/\#dirs
        "DIRS": [str(APPS_DIR / "templates")],
        # https://docs.djangoproject.com/en/dev/ref/settings/\#app-dirs
        "APP_DIRS": True,
        "OPTIONS": {
            # https://docs.djangoproject.com/en/dev/ref/settings/\#template-context-processors
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                # Endereço do WebSocket e não lidas da navbar (chat/notificações)
                "realtime.context_processors.realtime",
            ],
            # {% load icons %}: sprite SVG dos ícones (#54)
            # {% load avatars %}: avatar padrão com iniciais (#152)
            "libraries": {
                "icons": "cineclub.templatetags.icons",
                "avatars": "cineclub.templatetags.avatars",
            },
        },
    },
]

# https://docs.djangoproject.com/en/dev/ref/settings/\#form-renderer
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

# FIXTURES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#fixture-dirs
FIXTURE_DIRS = (str(APPS_DIR / "fixtures"),)

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#session-cookie-httponly
SESSION_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/\#csrf-cookie-httponly
CSRF_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/\#x-frame-options
X_FRAME_OPTIONS = "DENY"

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND",
    default="django.core.mail.backends.smtp.EmailBackend",
)
# https://docs.djangoproject.com/en/dev/ref/settings/\#email-timeout
EMAIL_TIMEOUT = 5

# ADMIN
# ------------------------------------------------------------------------------
# Django Admin URL.
ADMIN_URL = "admcc/"
# https://docs.djangoproject.com/en/dev/ref/settings/\#admins
ADMINS = ['"Tallys Cesar" <tallyscesardev@gmail.com>']
# https://docs.djangoproject.com/en/dev/ref/settings/\#managers
MANAGERS = ADMINS

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/\#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "()": "observability.logs.ContextFormatter",
            "format": "%(levelname)s %(asctime)s %(module)s [%(request_id)s] %(message)s",
        },
    },
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
}

REDIS_URL = env("REDIS_URL", default="redis://redis:6379/0")
REDIS_SSL = REDIS_URL.startswith("rediss://")

# TEMPO REAL (chat e notificações)
# ------------------------------------------------------------------------------
# O channel layer leva os eventos dos processos do Gunicorn (onde a mensagem
# é gravada) até o serviço WebSocket (onde a pessoa está conectada).
# https://channels.readthedocs.io/en/stable/topics/channel_layers.html
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [REDIS_URL],
            "prefix": "cineclub:ws",
            "expiry": 30,
            "capacity": 200,
        },
    },
}
# Vazio: o navegador usa o mesmo host da página (wss://<host>/ws/, roteado
# pelo Traefik). No ambiente local o WebSocket roda em outra porta.
WEBSOCKET_URL = env("DJANGO_WEBSOCKET_URL", default="")


# Cadastro
# ------------------------------------------------------------------------------
# Liga/desliga a criação de contas no site (/accounts/login/) e na API
# (POST /api/v1/auth/register/).
ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", True)

# MONITORAMENTO
# ------------------------------------------------------------------------------
# Token que o Prometheus manda em `Authorization: Bearer`. Vazio, `/metrics`
# responde 404 (e fica aberto só com DEBUG).
METRICS_TOKEN = env("DJANGO_METRICS_TOKEN", default="")
# A partir deste tempo, a linha de acesso sai como WARNING.
SLOW_REQUEST_MS = env.int("DJANGO_SLOW_REQUEST_MS", default=1000)

# AUDITORIA
# ------------------------------------------------------------------------------
# Chave do encadeamento dos eventos (audit.chain). Separada da SECRET_KEY para
# que trocar uma não invalide a outra; vazia, usa a SECRET_KEY.
AUDIT_HMAC_KEY = env("DJANGO_AUDIT_HMAC_KEY", default="")
# Prazo de guarda, em dias. Padrão de seis meses, a referência do art. 15 do
# Marco Civil da Internet para registros de acesso; `audit_purge` descarta o
# que passou disso.
AUDIT_RETENTION_DAYS = env.int("DJANGO_AUDIT_RETENTION_DAYS", default=184)

# django-rest-framework
# -------------------------------------------------------------------------------
# django-rest-framework - https://www.django-rest-framework.org/api-guide/settings/
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.LimitOffsetPagination",
    "PAGE_SIZE": 20,
    # Limite geral por IP (anônimos) e por usuário, mais os escopos das views
    # que declaram `throttle_scope`/`write_throttle_scope` (#99, #148). O
    # site usa as mesmas taxas (accounts.throttling.rate_limited).
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
        "accounts.throttling.WriteRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": env("DJANGO_THROTTLE_ANON", default="60/min"),
        "user": env("DJANGO_THROTTLE_USER", default="300/min"),
        "login": env("DJANGO_THROTTLE_LOGIN", default="10/min"),
        "register": env("DJANGO_THROTTLE_REGISTER", default="10/hour"),
        "tmdb": env("DJANGO_THROTTLE_TMDB", default="30/min"),
        "content": env("DJANGO_THROTTLE_CONTENT", default="20/min"),
        "actions": env("DJANGO_THROTTLE_ACTIONS", default="60/min"),
        "messages": env("DJANGO_THROTTLE_MESSAGES", default="40/min"),
        # Trocar senha, editar perfil e excluir conta; pedir código de nova senha (#151)
        "account": env("DJANGO_THROTTLE_ACCOUNT", default="10/min"),
        "password_reset": env("DJANGO_THROTTLE_PASSWORD_RESET", default="5/hour"),
        # Códigos por e-mail: digitar e pedir outro (accounts.codes).
        "code_check": env("DJANGO_THROTTLE_CODE_CHECK", default="10/min"),
        "code_send": env("DJANGO_THROTTLE_CODE_SEND", default="10/hour"),
    },
}

# Login bloqueado depois de N senhas erradas do mesmo IP para o mesmo e-mail,
# no site e na API (#99). Ver accounts/throttling.py.
LOGIN_FAILURE_LIMIT = env.int("DJANGO_LOGIN_FAILURE_LIMIT", default=5)
LOGIN_FAILURE_WINDOW = env.int("DJANGO_LOGIN_FAILURE_WINDOW", default=15 * 60)

# djangorestframework-simplejwt - https://django-rest-framework-simplejwt.readthedocs.io/
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int("JWT_ACCESS_MINUTES", default=60),
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("JWT_REFRESH_DAYS", default=7)),
    "ROTATE_REFRESH_TOKENS": True,
    # O refresh usado na rotação (ou no logout) vai para a blacklist (#99).
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# django-cors-headers - https://github.com/adamchainz/django-cors-headers\#setup
CORS_URLS_REGEX = r"^/api/.*$"

# By Default swagger ui is available only to admin user(s). You can change permission classes to change that
# See more configuration options at https://drf-spectacular.readthedocs.io/en/latest/settings.html\#settings
SPECTACULAR_SETTINGS = {
    "TITLE": "CineClub API",
    "DESCRIPTION": (
        "API REST do CineClub, rede social para cinéfilos. Projeto Integrador I "
        "(ADS, IFRN Campus Pau dos Ferros) de Tallys Cesar Gurgel Batista."
    ),
    "VERSION": "1.0.0",
    # Swagger aberto para a banca poder consultar sem login de admin
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],
    "SCHEMA_PATH_PREFIX": "/api/",
    "COMPONENT_SPLIT_REQUEST": True,
    "ENUM_NAME_OVERRIDES": {"MediaTypeEnum": "posts.models.MEDIA_TYPE_CHOICES"},
}

# Your stuff...
# ------------------------------------------------------------------------------
# TMDB (The Movie Database) - https://developer.themoviedb.org/docs
# Preferível: read access token (API v4), enviado no header Authorization e
# por isso fora de URLs e logs. A TMDB_API_KEY (query string) é o fallback.
TMDB_READ_ACCESS_TOKEN = env("TMDB_READ_ACCESS_TOKEN", default="")
TMDB_API_KEY = env("TMDB_API_KEY", default="")
TMDB_BASE_URL = "https://api.themoviedb.org/3"
TMDB_LANGUAGE = "pt-BR"
TMDB_CACHE_TTL = 60 * 60 * 6  # 6 horas

# django-jazzmin - https://django-jazzmin.readthedocs.io/configuration/
JAZZMIN_SETTINGS = {
    "site_title": "CineClub Admin",
    "site_header": "CineClub",
    "site_brand": "CineClub",
    "site_logo": "images/logo-admin.svg",
    "site_logo_classes": "",
    "site_icon": "images/favicons/favicon.png",
    "welcome_sign": "Painel de administração do CineClub",
    "copyright": "CineClub",
    "search_model": ["users.User", "posts.Post"],
    "user_avatar": lambda user: user.profile.avatar_url,
    "topmenu_links": [
        {"name": "Painel", "url": "admin:index"},
        {
            "name": "Monitoramento",
            "url": "monitoring",
            # Permissão que não existe no banco: só o superadmin a "tem".
            "permissions": ["audit.view_auditevent"],
        },
        {"name": "Ver site", "url": "posts:feed", "new_window": True},
        {"name": "API", "url": "api-docs", "new_window": True},
    ],
    "dashboard_counts": [
        "users.User",
        "posts.Post",
        "posts.Comment",
        "ratings.Rating",
    ],
    "order_with_respect_to": [
        "users",
        "accounts",
        "posts",
        "forum",
        "ratings",
        "watchlist",
        "audit",
        "auth",
    ],
    "hide_apps": ["sites", "token_blacklist"],
    "icons": {
        "auth": "fas fa-shield-halved",
        "auth.Group": "fas fa-users-gear",
        "users": "fas fa-users",
        "users.User": "fas fa-user",
        "accounts.Profile": "fas fa-id-card",
        "accounts.Follow": "fas fa-user-plus",
        "posts.Post": "fas fa-clapperboard",
        "posts.Comment": "fas fa-comment",
        "posts.Like": "fas fa-heart",
        "posts.Recommendation": "fas fa-retweet",
        "forum.ForumMessage": "fas fa-comments",
        "ratings.Rating": "fas fa-star",
        "watchlist.WatchlistItem": "fas fa-bookmark",
        "audit": "fas fa-clipboard-list",
        "audit.AuditEvent": "fas fa-clipboard-list",
    },
    "custom_css": "css/admin.css",
}
JAZZMIN_UI_TWEAKS = {
    "primary": "#e2b96e",
    "default_theme_mode": "dark",
    "navbar_fixed": True,
}
