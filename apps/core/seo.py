"""
Search engines and link previews.

- seo(): context processor giving every page its canonical address and
  telling search engines to skip private pages (accounts, bookings, cart,
  staff dashboard...).
- *_schema(): schema.org data (JSON-LD) so Google understands the hotel,
  its rooms and the restaurant menu.
- Sitemaps and robots.txt.
"""

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.http import HttpResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.http import require_GET

from apps.core.money import money

# Pages only meaningful to a logged-in guest or staff member.
PRIVATE_NAMESPACES = {"accounts", "dashboard", "reservations", "admin"}
PRIVATE_URL_NAMES = {
    "cart", "cart_add", "cart_update", "checkout",
    "order_detail", "cancel_order", "table_confirmation",
}


def seo(request):
    site_url = f"{request.scheme}://{request.get_host()}"
    match = request.resolver_match
    noindex = (
        match is None  # error pages
        or bool(PRIVATE_NAMESPACES & set(match.namespaces))
        or match.url_name in PRIVATE_URL_NAMES
    )
    return {
        "hotel": settings.HOTEL,
        "site_description": settings.SITE_DESCRIPTION,
        "site_url": site_url,
        "canonical_url": site_url + request.path,
        "share_image": site_url + static("images/share-cover.jpg"),
        "noindex": noindex,
        "demo_mode": settings.DEMO_MODE,
        # Room and dish photos come from Supabase Storage on the live site.
        "media_origin": (
            f"https://{settings.SUPABASE_PROJECT_REF}.supabase.co"
            if settings.USE_SUPABASE_STORAGE else ""
        ),
    }


def _absolute(request, url):
    return url if url.startswith("http") else request.build_absolute_uri(url)


def _hotel(request):
    return {
        "@type": "Hotel",
        "name": settings.SITE_NAME,
        "url": request.build_absolute_uri(reverse("core:home")),
    }


def hotel_schema(request, rooms):
    prices = [room.price_per_night for room in rooms]
    data = {
        "@context": "https://schema.org",
        **_hotel(request),
        **settings.HOTEL["schema"],
        "description": settings.SITE_DESCRIPTION,
        "image": request.build_absolute_uri(static("images/share-cover.jpg")),
        "checkinTime": settings.HOTEL["checkin_time"],
        "checkoutTime": settings.HOTEL["checkout_time"],
        "currenciesAccepted": settings.HOTEL["currency"],
        "paymentAccepted": "Cash",
        "containsPlace": {
            "@type": "Restaurant",
            "name": f"{settings.SITE_NAME} kitchen",
            "servesCuisine": settings.HOTEL["cuisine"],
            "hasMenu": request.build_absolute_uri(reverse("restaurant:menu")),
            "acceptsReservations": request.build_absolute_uri(reverse("restaurant:book_table")),
        },
    }
    if prices:
        data["priceRange"] = f"{money(min(prices))} – {money(max(prices))} per night"
    return data


def room_schema(request, room):
    data = {
        "@context": "https://schema.org",
        "@type": "HotelRoom",
        "name": f"{room.room_type.name}, room {room.room_number}",
        "description": room.description or room.room_type.description,
        "url": request.build_absolute_uri(),
        "occupancy": {"@type": "QuantitativeValue", "maxValue": room.room_type.max_occupancy},
        "containedInPlace": _hotel(request),
    }
    if room.image:
        data["image"] = _absolute(request, room.image.url)
    return data


def menu_schema(request, categories):
    return {
        "@context": "https://schema.org",
        "@type": "Restaurant",
        "name": f"{settings.SITE_NAME} kitchen",
        "url": request.build_absolute_uri(reverse("restaurant:menu")),
        "servesCuisine": settings.HOTEL["cuisine"],
        "containedInPlace": _hotel(request),
        "hasMenu": {
            "@type": "Menu",
            "hasMenuSection": [
                {
                    "@type": "MenuSection",
                    "name": category.name,
                    "hasMenuItem": [
                        {
                            "@type": "MenuItem",
                            "name": item.name,
                            **({"description": item.description} if item.description else {}),
                            **({"image": _absolute(request, item.image.url)} if item.image else {}),
                            "offers": {"@type": "Offer", "price": f"{item.price:.2f}", "priceCurrency": settings.HOTEL["currency"]},
                        }
                        for item in category.available_items
                    ],
                }
                for category in categories
            ],
        },
    }


# ── Sitemap ──

class PageSitemap(Sitemap):
    changefreq = "weekly"

    def items(self):
        return ["core:home", "hotel:room_list", "restaurant:menu", "restaurant:book_table",
                "core:privacy", "core:terms"]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        if item in ("core:privacy", "core:terms"):
            return 0.2
        return 1.0 if item == "core:home" else 0.8


class RoomSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.7

    def items(self):
        from apps.hotel.views import _public_rooms
        return _public_rooms().order_by("room_number")

    def location(self, room):
        return reverse("hotel:room_detail", args=[room.pk])

    def lastmod(self, room):
        return room.updated_at


SITEMAPS = {"pages": PageSitemap, "rooms": RoomSitemap}


@require_GET
def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /dashboard/",
        "Disallow: /accounts/",
        "Disallow: /reservations/",
        "Disallow: /restaurant/cart/",
        "Disallow: /restaurant/checkout/",
        "Disallow: /restaurant/order/",
        "",
        f"Sitemap: {request.build_absolute_uri(reverse('sitemap'))}",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")
