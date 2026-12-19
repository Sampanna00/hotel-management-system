
import datetime

from django.conf import settings
from django.db.models import BooleanField, ExpressionWrapper, Q
from django.shortcuts import render
from django.views.decorators.http import require_GET

from apps.hotel.models import Room

from .photo_credits import PHOTO_CREDITS
from .seo import hotel_schema
from apps.restaurant.models import MenuItem


HOME_ROOMS = 4
HOME_DISHES = 4

# Change this when the wording of the privacy or terms page changes.
LEGAL_UPDATED = datetime.date(2026, 12, 19)


def one_room_per_type(rooms):
    """
    Pick one room to show for each room type, cheapest type first.

    Each type is shown by a room with a photo if it has one, then by its
    lowest price and room number.
    """
    best = {}
    for room in rooms:
        key = (not room.image, room.price_per_night, room.room_number)
        current = best.get(room.room_type_id)
        if current is None or key < current[0]:
            best[room.room_type_id] = (key, room)
    picked = [room for _, room in best.values()]
    return sorted(picked, key=lambda r: (r.price_per_night, r.room_type.name))


def home(request):
    # Rooms that can be booked: occupied rooms are still free on other
    # dates, rooms under maintenance are hidden.
    all_rooms = list(
        Room.objects
        .select_related("room_type")
        .filter(room_type__is_active=True)
        .exclude(status=Room.Status.MAINTENANCE)
        .order_by("room_number")
    )
    rooms = one_room_per_type(all_rooms)[:HOME_ROOMS]

    # Dishes staff marked as featured; if there are fewer than four, the
    # rest of the row is filled with dishes that have a photo, then others.
    dishes = (
        MenuItem.objects
        .select_related("category")
        .filter(is_available=True, category__is_active=True)
    )
    menu_items = list(dishes.filter(is_featured=True).order_by("category__name", "name")[:HOME_DISHES])
    if len(menu_items) < HOME_DISHES:
        extra = (
            dishes.exclude(pk__in=[d.pk for d in menu_items])
            .annotate(no_photo=ExpressionWrapper(Q(image=""), output_field=BooleanField()))
            .order_by("no_photo", "category__name", "name")
        )
        menu_items += list(extra[:HOME_DISHES - len(menu_items)])

    context = {
        "rooms": rooms,
        "menu_items": menu_items,
        "schema": hotel_schema(request, all_rooms),
    }

    return render(
        request,
        "core/home.html",
        context
    )


@require_GET
def favicon(request):
    """The hotel's initial in its own colours."""
    response = render(request, "core/favicon.svg", {"hotel": settings.HOTEL},
                      content_type="image/svg+xml")
    response["Cache-Control"] = "public, max-age=86400"
    return response


def server_error(request):
    """The 500 page. Rendered without the request, so nothing that may be
    broken (session, cart, database) is touched."""
    return render(None, "500.html", {"hotel": settings.HOTEL}, status=500)


def photo_credits(request):
    return render(request, "core/photo_credits.html", {"credits": PHOTO_CREDITS})


def privacy(request):
    return render(request, "core/privacy.html", {
        "updated": LEGAL_UPDATED,
        "uses_brevo": bool(settings.BREVO_API_KEY),
    })


def terms(request):
    return render(request, "core/terms.html", {"updated": LEGAL_UPDATED})
