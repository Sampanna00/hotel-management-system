from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import path, include
from django.views.generic import RedirectView

from apps.core.seo import SITEMAPS, robots_txt
from apps.core.views import favicon
from django.conf import settings
from django.conf.urls.static import static


handler500 = "apps.core.views.server_error"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("robots.txt", robots_txt),
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("favicon.svg", favicon, name="favicon"),
    # Browsers also ask for /favicon.ico; send them to the SVG.
    path("favicon.ico", RedirectView.as_view(pattern_name="favicon")),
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