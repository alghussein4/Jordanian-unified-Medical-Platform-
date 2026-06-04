from django.urls import path

from .views import UltrasoundHealthView, UltrasoundSegmentView

urlpatterns = [
    path("segment/", UltrasoundSegmentView.as_view(), name="ultrasound-segment"),
    path("health/", UltrasoundHealthView.as_view(), name="ultrasound-health"),
]
