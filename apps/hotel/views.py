from datetime import date
from urllib.parse import urlencode

from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, render

from apps.core.seo import room_schema
from apps.reservations.models import Reservation

from .models import Room, RoomType


def _parse_date(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _public_rooms():
    """Rooms guests may see: active type, not under maintenance."""
    return (
        Room.objects
        .select_related("room_type")
        .filter(room_type__is_active=True)
        .exclude(status=Room.Status.MAINTENANCE)
    )


def _booked(check_in, check_out):
    """Active reservations overlapping [check_in, check_out) for a room."""
    return Reservation.objects.filter(
        room=OuterRef("pk"),
        status__in=Reservation.ACTIVE_STATUSES,
        check_in__lt=check_out,
        check_out__gt=check_in,
    )

def _is_booked(room, check_in, check_out):
    """True if this one room has an active reservation overlapping the dates."""
    return Reservation.objects.filter(
        room=room,
        status__in=Reservation.ACTIVE_STATUSES,
        check_in__lt=check_out,
        check_out__gt=check_in,
    ).exists()


def _search(request):
    """Read and validate the dates/guests from the query string."""
    raw_in = request.GET.get("check_in", "")
    raw_out = request.GET.get("check_out", "")
    check_in = _parse_date(raw_in)
    check_out = _parse_date(raw_out)

    error = None
    if raw_in or raw_out:
        if not (check_in and check_out):
            error = "Please choose both a check-in and a check-out date."
        elif check_in < date.today():
            error = "Check-in can't be in the past."
        elif check_out <= check_in:
            error = "Check-out must be after check-in."

    dates_ok = bool(check_in and check_out) and error is None
    if not dates_ok:
        check_in = check_out = None

    try:
        guests = int(request.GET.get("guests", ""))
    except ValueError:
        guests = None
    if guests is not None and guests < 1:
        guests = None

    params = {}
    if dates_ok:
        params["check_in"] = check_in.isoformat()
        params["check_out"] = check_out.isoformat()
    if guests:
        params["guests"] = guests

    return {
        "check_in": check_in,
        "check_out": check_out,
        "dates_ok": dates_ok,
        "nights": (check_out - check_in).days if dates_ok else 0,
        "guests": guests,
        "error": error,
        "query": urlencode(params),
        "form_in": raw_in,
        "form_out": raw_out,
    }


def room_list(request):
    s = _search(request)
    rooms = _public_rooms()

    type_id = request.GET.get("room_type", "")
    selected_type = int(type_id) if type_id.isdigit() else None
    if selected_type:
        rooms = rooms.filter(room_type_id=selected_type)

    if s["guests"]:
        rooms = rooms.filter(room_type__max_occupancy__gte=s["guests"])

    if s["dates_ok"]:
        rooms = (
            rooms
            .annotate(is_booked=Exists(_booked(s["check_in"], s["check_out"])))
            .filter(is_booked=False)
        )

    context = {
        **s,
        "rooms": rooms.order_by("room_number"),
        "room_types": RoomType.objects.filter(is_active=True),
        "selected_type": selected_type,
    }
    return render(request, "hotel/room_list.html", context)


def room_detail(request, pk):
    room = get_object_or_404(_public_rooms(), pk=pk)
    s = _search(request)

    available = None
    total = None
    if s["dates_ok"]:
        available = not _is_booked(room, s["check_in"], s["check_out"])
        total = room.price_per_night * s["nights"]

    too_many_guests = bool(
        s["guests"] and s["guests"] > room.room_type.max_occupancy
    )

    more_rooms = (
        _public_rooms()
        .exclude(pk=room.pk)
        .order_by("room_number")[:3]
    )

    context = {
        **s,
        "room": room,
        "available": available,
        "total": total,
        "too_many_guests": too_many_guests,
        "more_rooms": more_rooms,
        "schema": room_schema(request, room),
    }
    return render(request, "hotel/room_detail.html", context)