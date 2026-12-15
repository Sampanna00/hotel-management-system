from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.templatetags.static import static as static_url
from django.urls import path, include
from django.views.generic import RedirectView

from apps.core.seo import SITEMAPS, robots_txt
from django.conf import settings
from django.conf.urls.static import static


urlpatterns = [
    path("admin/", admin.site.urls),
    path("robots.txt", robots_txt),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("favicon.ico", RedirectView.as_view(url=static_url("images/favicon.svg"), permanent=False)),
    path("", include("apps.core.urls")),
    path("rooms/", include("apps.hotel.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("reservations/", include("apps.reservations.urls")),
    path("", include("apps.restaurant.urls")),
    path("dashboard/", include("apps.dashboard.urls")),
]


# Serve uploaded media files during development (only when they are stored
# in the local media/ folder rather than Supabase Storage)
if settings.DEBUG and not settings.USE_SUPABASE_STORAGE:
    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )