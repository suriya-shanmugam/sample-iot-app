from django.urls import path
from .views import CameraListView, CameraCreateView, CameraUpdateView, CameraDeleteView

urlpatterns = [
    path("", CameraListView.as_view(), name="camera_list"),
    path("add/", CameraCreateView.as_view(), name="camera_add"),
    path("<int:pk>/edit/", CameraUpdateView.as_view(), name="camera_edit"),
    path("<int:pk>/delete/", CameraDeleteView.as_view(), name="camera_delete"),
]
