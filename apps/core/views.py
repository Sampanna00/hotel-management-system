
from django.shortcuts import render

from apps.hotel.models import Room

from .seo import hotel_schema
from apps.restaurant.models import MenuItem


def home(request):
    # Get the first four active hotel rooms.
    # Occupied rooms can still be advertised for future dates.
    # Maintenance rooms should not appear publicly.
    all_rooms = (
        Room.objects
        .select_related("room_type")
        .filter(
            room_type__is_active=True
        )
        .exclude(
            status=Room.Status.MAINTENANCE
        )
        .order_by("room_number")
    )
    rooms = all_rooms[:4]

    # Get four available restaurant dishes.
    # Exclude dishes belonging to inactive categories.
    menu_items = (
        MenuItem.objects
        .select_related("category")
        .filter(
            is_available=True,
            category__is_active=True
        )
        .order_by("category__name", "name")[:4]
    )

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
