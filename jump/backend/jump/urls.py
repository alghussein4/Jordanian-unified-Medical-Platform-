from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.accounts.views import ThrottledTokenRefreshView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/auth/refresh", ThrottledTokenRefreshView.as_view(), name="token_refresh"),
    path("api/v1/", include("apps.patients.urls")),
    path("api/v1/records/", include("apps.records.urls")),
    path("api/v1/coordination/", include("apps.coordination.urls")),
    path("api/v1/surveillance/", include("apps.surveillance.urls")),
    path("api/v1/intelligence/", include("apps.intelligence.urls")),
    path("api/v1/portal/", include("apps.portal.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/ultrasound/", include("apps.ultrasound.urls")),
    path("api/v1/", include("apps.common.urls")),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
