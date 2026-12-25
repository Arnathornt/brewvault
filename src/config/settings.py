"""Settings for local use. The defaults are not safe for a deployed instance (ADR 0003, F2)."""

import os

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-local-development-only")
DEBUG = os.environ.get("DJANGO_DEBUG", "true") == "true"

# No auth, admin or sessions until login is decided (ADR 0008).
INSTALLED_APPS = [
    "django.contrib.postgres",
    "catalog",
    "collection",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        "NAME": os.environ.get("POSTGRES_DB", "brewvault"),
        "USER": os.environ.get("POSTGRES_USER", "brewvault"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "brewvault"),
    }
}

USE_TZ = True
TIME_ZONE = "UTC"
