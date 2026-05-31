from django.urls import path
from .views import AuditHistoryView, ClientConfigView, MetricsView

urlpatterns = [
    path("history/", AuditHistoryView.as_view(), name="audit-history"),
    path("metrics", MetricsView.as_view(), name="metrics"),
    path("config/", ClientConfigView.as_view(), name="client-config"),
]
