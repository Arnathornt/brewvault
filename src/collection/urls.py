from django.urls import path

from collection import views

app_name = "collection"

urlpatterns = [
    path("copies/", views.copy_list, name="copy-list"),
    path("movements/", views.movement_new, name="movement-new"),
    path("locations/", views.location_list, name="location-list"),
    path("locations/<int:location_id>/", views.location_edit, name="location-edit"),
    path("imports/new/", views.import_new, name="import-new"),
]
