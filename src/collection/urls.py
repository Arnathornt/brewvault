from django.urls import path

from collection import views

app_name = "collection"

urlpatterns = [
    path("copies/", views.copy_list, name="copy-list"),
    path("copies/add/", views.copy_add, name="copy-add"),
    path("copies/selected/", views.copy_selected, name="copy-selected"),
    path("copies/edit/", views.copy_edit, name="copy-edit"),
    path("copies/remove/", views.copy_remove, name="copy-remove"),
    path("additions/<int:addition_id>/undo/", views.addition_undo, name="addition-undo"),
    path("removals/", views.removal_list, name="removal-list"),
    path("cards/<uuid:card_id>/", views.card_detail, name="card-detail"),
    path("movements/", views.movement_new, name="movement-new"),
    path("movements/<int:movement_id>/", views.movement_detail, name="movement-detail"),
    path("movements/<int:movement_id>/undo/", views.movement_undo, name="movement-undo"),
    path("history/", views.history, name="history"),
    path("locations/", views.location_list, name="location-list"),
    path("locations/<int:location_id>/", views.location_edit, name="location-edit"),
    path("imports/new/", views.import_new, name="import-new"),
]
