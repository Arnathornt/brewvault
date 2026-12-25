from django.urls import path

from collection import views

app_name = "collection"

urlpatterns = [
    path("copies/", views.copy_list, name="copy-list"),
    path("imports/new/", views.import_new, name="import-new"),
]
