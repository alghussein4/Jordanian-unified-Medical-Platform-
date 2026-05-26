from django.urls import path
from .views import AuditHistoryView, MetricsView

urlpatterns = [
    path("history/", AuditHistoryView.as_view(), name="audit-history"),
    path("metrics", MetricsView.as_view(), name="metrics"),
]
