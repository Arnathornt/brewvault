"""Settings for local use. The defaults are not safe for a deployed instance (ADR 0003, F2)."""

import os
from pathlib import Path

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-local-development-only")
DEBUG = os.environ.get("DJANGO_DEBUG", "true") == "true"

# No auth, admin or sessions until login is decided (ADR 0008).
INSTALLED_APPS = [
    "django.contrib.messages",
    "django.contrib.postgres",
    "catalog",
    "collection",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [Path(__file__).parent / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.contrib.messages.context_processors.messages"]},
    }
]
WSGI_APPLICATION = "config.wsgi.application"
# Notices such as "3 copies moved" travel in a cookie, so they need no sessions (ADR 0008).
MESSAGE_STORAGE = "django.contrib.messages.storage.cookie.CookieStorage"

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
