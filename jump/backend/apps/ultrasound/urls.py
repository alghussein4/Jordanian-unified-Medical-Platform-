from django.urls import path

from .views import (
    UltrasoundHealthView,
    UltrasoundResultView,
    UltrasoundSegmentView,
)

urlpatterns = [
    path("segment/", UltrasoundSegmentView.as_view(), name="ultrasound-segment"),
    path(
        "segment/<str:task_id>/",
        UltrasoundResultView.as_view(),
        name="ultrasound-result",
    ),
    path("health/", UltrasoundHealthView.as_view(), name="ultrasound-health"),
]
