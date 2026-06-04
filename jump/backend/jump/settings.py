"""Django settings for the JUMP backend."""

import glob
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent

# ── Prometheus multiprocess directory ─────────────────────────────────────
# With multiple gunicorn workers, each worker writes counter shard files
# into this directory; ``MultiProcessCollector`` folds them into one
# fleet-wide total at scrape time (see apps/common/views.py).
#
# Must be set BEFORE prometheus_client is imported anywhere. We set a
# default here so management commands ("manage.py shell", tests, etc.)
# also get a coherent dir. Gunicorn's master process re-wipes this dir
# via its pre-fork hook (see jump/gunicorn.conf.py); on a single
# management invocation we wipe it inline below so stale files from a
# previous run never inflate counters.
_PROM_DIR = os.environ.setdefault(
    "PROMETHEUS_MULTIPROC_DIR",
    str(BASE_DIR / ".prometheus_multiproc"),
)
try:
    os.makedirs(_PROM_DIR, exist_ok=True)
    if os.environ.get("PROMETHEUS_MULTIPROC_WIPE_ON_IMPORT", "true").lower() == "true":
        for _f in glob.glob(os.path.join(_PROM_DIR, "*.db")):
            try:
                os.unlink(_f)
            except OSError:
                pass
except OSError:
    # Read-only filesystem or similar — fall back to in-process mode by
    # unsetting the env var so MetricsView uses the default registry.
    os.environ.pop("PROMETHEUS_MULTIPROC_DIR", None)

DEBUG = os.environ.get("DJANGO_DEBUG", "false").lower() == "true"

_DEV_SECRET = "dev-only-not-for-production-jump-jordanian-unified-medical-platform"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or (_DEV_SECRET if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError(
        "DJANGO_SECRET_KEY env var is required when DJANGO_DEBUG is false. "
        "Set it before running in production."
    )

_DEV_JWT_SECRET = "dev-only-jwt-signing-key-jump-jordanian-unified-medical-platform"
_JWT_SIGNING_KEY = os.environ.get("DJANGO_JWT_SIGNING_KEY") or (_DEV_JWT_SECRET if DEBUG else None)
if not _JWT_SIGNING_KEY:
    raise RuntimeError(
        "DJANGO_JWT_SIGNING_KEY env var is required when DJANGO_DEBUG is false. "
        "Set it before running in production."
    )

# Hosts: open in dev (some hosting platforms rewrite the Host header), explicit in prod.
_default_hosts = "*" if DEBUG else "localhost,127.0.0.1,healthcheck.railway.app"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", _default_hosts).split(",") if h.strip()]

# When deployed on Railway, also accept the auto-assigned public domain.
_railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
if _railway_domain and _railway_domain not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_railway_domain)

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get(
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "http://localhost:5000,http://localhost:8000,http://localhost",
    ).split(",") if o.strip()
]

# Railway support: when deployed on Railway, auto-trust the platform-assigned
# public domain and the internal healthcheck host so deploys work without
# hand-maintaining DJANGO_ALLOWED_HOSTS. This is additive and scoped (never a
# wildcard), so production host validation stays strict everywhere else.
_ON_RAILWAY = any(
    os.environ.get(k)
    for k in (
        "RAILWAY_PUBLIC_DOMAIN",
        "RAILWAY_ENVIRONMENT",
        "RAILWAY_ENVIRONMENT_NAME",
        "RAILWAY_PROJECT_ID",
        "RAILWAY_SERVICE_ID",
    )
)
if _ON_RAILWAY:
    _railway_public_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    if _railway_public_domain:
        if _railway_public_domain not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_railway_public_domain)
        _railway_origin = f"https://{_railway_public_domain}"
        if _railway_origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_railway_origin)
    # Railway's load balancer probes the deploy with this Host header; it must
    # be allowed or every healthcheck returns HTTP 400 and the deploy is marked
    # unhealthy and rolled back.
    if "healthcheck.railway.app" not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append("healthcheck.railway.app")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "apps.common",
    "apps.accounts",
    "apps.patients",
    "apps.records",
    "apps.coordination",
    "apps.surveillance",
    "apps.intelligence",
    "apps.portal",
    "apps.notifications",
    "apps.ultrasound",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "jump.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "jump.wsgi.application"


def _database_from_env():
    url = os.environ.get("DATABASE_URL")
    if url:
        parsed = urlparse(url)
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username or "",
            "PASSWORD": parsed.password or "",
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or 5432),
            "OPTIONS": {"sslmode": "require"} if parsed.hostname and "neon" in parsed.hostname else {},
        }
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("PGDATABASE", "postgres"),
        "USER": os.environ.get("PGUSER", "postgres"),
        "PASSWORD": os.environ.get("PGPASSWORD", ""),
        "HOST": os.environ.get("PGHOST", "localhost"),
        "PORT": os.environ.get("PGPORT", "5432"),
    }


DATABASES = {"default": _database_from_env()}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = []

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Amman"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Email / SMTP ---------------------------------------------------------
# Real Gmail SMTP is used when EMAIL_HOST_USER + EMAIL_HOST_PASSWORD secrets
# are present (a Gmail address and a 16-char App Password). When they are not
# set we fall back to the console backend so account-creation and donor
# certificate flows degrade gracefully in dev instead of raising.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "true").lower() == "true"
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "20"))
DEFAULT_FROM_EMAIL = (
    os.environ.get("DEFAULT_FROM_EMAIL")
    or (f"JUMP Platform <{EMAIL_HOST_USER}>" if EMAIL_HOST_USER else "JUMP Platform <no-reply@jump.jo>")
)
if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Absolute URL of the public site, used to build login links inside emails.
# Falls back to the first configured production domain, then localhost.
FRONTEND_BASE_URL = (
    os.environ.get("FRONTEND_BASE_URL")
    or (os.environ.get("REPLIT_DOMAINS", "").split(",")[0].strip() and
        "https://" + os.environ.get("REPLIT_DOMAINS", "").split(",")[0].strip())
    or "http://localhost:5000"
)

# Bearer token required to scrape GET /api/v1/metrics from non-loopback
# clients. Optional: if unset, only loopback (127.0.0.1 / ::1) requests are
# allowed, which keeps local dev painless and forces public deployments to
# either front the endpoint with a network ACL or set this token for their
# scraper. See apps/common/AUDIT_METRICS.md.
METRICS_SCRAPE_TOKEN = os.environ.get("METRICS_SCRAPE_TOKEN") or None

# Round 3: cap multipart upload payload at 10MB. Anything larger is rejected
# before it ever hits a view, protecting both the AI patient-file pipeline
# and the new drag-and-drop import endpoint.
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_RENDERER_CLASSES": (
        "rest_framework.renderers.JSONRenderer",
    ),
    "DEFAULT_PARSER_CLASSES": (
        "rest_framework.parsers.JSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ),
    "DEFAULT_THROTTLE_CLASSES": (
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ),
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/minute",
        "user": "300/minute",
        "login": "5/minute",
        "token_refresh": "10/minute",
        "portal_register": "5/hour",
        "signup": "10/hour",
        "document_upload": "10/minute",
        "patient_file_generate": "5/minute",
        "ultrasound_segment": "6/minute",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=12),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "SIGNING_KEY": _JWT_SIGNING_KEY,
}

# In dev the React app talks to Django through Vite's same-origin /api proxy,
# so CORS is not strictly needed. We still open it in DEBUG to keep direct
# Postman / curl access painless. In prod, only explicitly allow-listed
# origins (set via env) are accepted.
_cors_env = os.environ.get("DJANGO_CORS_ALLOWED_ORIGINS", "")
CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors_env.split(",") if o.strip()]
CORS_ALLOW_ALL_ORIGINS = DEBUG and not CORS_ALLOWED_ORIGINS
CORS_ALLOW_CREDENTIALS = True

REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")

# ── Cache + session storage ───────────────────────────────────────────────
# Sessions are stored in Redis (fast) with a Postgres write-through fallback
# (`cached_db`) so that a Redis restart never logs hospital users out mid-shift.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
        "TIMEOUT": 300,
    },
}
SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
SESSION_CACHE_ALIAS = "default"
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 hours

CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_TASK_ALWAYS_EAGER = os.environ.get("CELERY_EAGER", "false").lower() == "true"
CELERY_TIMEZONE = TIME_ZONE
CELERY_BEAT_SCHEDULE = {
    "tick-cold-ischemia": {
        "task": "apps.coordination.tasks.tick_cold_ischemia",
        "schedule": 60.0,
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.db.backends": {"level": "WARNING", "handlers": ["console"], "propagate": False},
    },
}
