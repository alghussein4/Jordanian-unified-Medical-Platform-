from django.urls import path
from .views import AuditHistoryView

urlpatterns = [
    path("history/", AuditHistoryView.as_view(), name="audit-history"),
]
