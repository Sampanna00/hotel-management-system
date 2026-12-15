from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.core.urls")),
    path("rooms/", include("apps.hotel.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("reservations/", include("apps.reservations.urls")),
    path("", include("apps.restaurant.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]


# Serve uploaded media files during development
if settings.DEBUG:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )