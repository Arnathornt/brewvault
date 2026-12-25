from django.urls import include, path
from django.views.generic import RedirectView

from config import views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="collection:copy-list")),
    path("health/", views.health, name="health"),
    path("", include("collection.urls")),
]
