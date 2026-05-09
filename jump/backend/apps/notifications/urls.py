from django.urls import path

from .views import NotificationListView, mark_read, unread_count

urlpatterns = [
    path("", NotificationListView.as_view()),
    path("unread-count/", unread_count),
    path("<int:pk>/read/", mark_read),
]
