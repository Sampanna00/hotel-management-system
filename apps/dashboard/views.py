import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.hotel.models import Room
from apps.reservations.models import Reservation
from apps.restaurant.models import Order, TableReservation

from .access import can_use, staff_area
from .workflow import ORDER_STEPS, ROOM_STEPS, TABLE_STEPS, actions, allowed


@login_required
def index(request):
    """Send staff to the board for their role."""
    if can_use(request.user, "restaurant") and not can_use(request.user, "hotel"):
        return redirect("dashboard:restaurant")
    if can_use(request.user, "hotel"):
        return redirect("dashboard:hotel")
    raise PermissionDenied


# ============================================================
# RESTAURANT BOARD
# ============================================================

def _picked_date(request):
    try:
        return datetime.date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        return timezone.localdate()


@staff_area("restaurant")
def restaurant(request):
    today = timezone.localdate()

    active = list(
        Order.objects
        .filter(status__in=ORDER_STEPS.keys())
        .select_related("customer", "table", "delivery_zone")
        .prefetch_related("items")
        .order_by("created_at")  # oldest first: cook in order
    )
    columns = []
    for status, title in (
        (Order.Status.PENDING, "New"),
        (Order.Status.PREPARING, "Preparing"),
        (Order.Status.READY, "Ready"),
    ):
        orders = [o for o in active if o.status == status]
        for o in orders:
            o.actions = actions(ORDER_STEPS, o.status)
        columns.append({"title": title, "status": status, "orders": orders})

    finished_today = (
        Order.objects
        .filter(created_at__date=today)
        .aggregate(
            completed=Count("pk", filter=Q(status=Order.Status.COMPLETED)),
            cancelled=Count("pk", filter=Q(status=Order.Status.CANCELLED)),
        )
    )

    day = _picked_date(request)
    bookings = list(
        TableReservation.objects
        .filter(date=day)
        .select_related("table", "customer")
        .order_by("time", "created_at")
    )
    for b in bookings:
        b.actions = actions(TABLE_STEPS, b.status)

    return render(request, "dashboard/restaurant.html", {
        "columns": columns,
        "finished_today": finished_today,
        "day": day,
        "today": today,
        "prev_day": day - datetime.timedelta(days=1),
        "next_day": day + datetime.timedelta(days=1),
        "bookings": bookings,
        "seats_booked": sum(
            b.guests for b in bookings if b.status in TableReservation.ACTIVE_STATUSES
        ),
    })


# ============================================================
# HOTEL BOARD
# ============================================================

@staff_area("hotel")
def hotel(request):
    today = timezone.localdate()
    base = Reservation.objects.select_related("customer", "room", "room__room_type")

    arrivals = list(
        base.filter(
            check_in__lte=today,
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
            check_out__gt=today,
        ).order_by("check_in", "room__room_number")
    )
    departures = list(
        base.filter(check_out__lte=today, status=Reservation.Status.CHECKED_IN)
        .order_by("check_out", "room__room_number")
    )
    staying = list(
        base.filter(check_out__gt=today, status=Reservation.Status.CHECKED_IN)
        .order_by("check_out", "room__room_number")
    )
    requests = list(
        base.filter(check_in__gt=today, status=Reservation.Status.PENDING)
        .order_by("check_in")
    )
    for r in arrivals + departures + staying + requests:
        r.actions = actions(ROOM_STEPS, r.status)
        if r.check_in > today:
            # Can't check in before the arrival date.
            r.actions = [a for a in r.actions if a[0] != Reservation.Status.CHECKED_IN]

    booked_tonight = set(
        Reservation.objects
        .filter(
            status__in=Reservation.ACTIVE_STATUSES,
            check_in__lte=today,
            check_out__gt=today,
        )
        .values_list("room_id", flat=True)
    )
    rooms = list(Room.objects.select_related("room_type").order_by("room_number"))
    for room in rooms:
        room.booked_tonight = room.pk in booked_tonight

    return render(request, "dashboard/hotel.html", {
        "today": today,
        "arrivals": arrivals,
        "departures": departures,
        "staying": staying,
        "requests": requests,
        "rooms": rooms,
    })


# ============================================================
# STATUS CHANGES
# ============================================================

def _back(request, fallback):
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(
        nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(nxt)
    return redirect(fallback)


def _change_status(request, queryset, lookup, steps, describe, before_save=None):
    """
    Move a record to the status in POST["to"]. POST["from"] is the
    status the staff member saw; if someone else changed it since,
    nothing happens and they're told so.
    """
    new = request.POST.get("to", "")
    seen = request.POST.get("from", "")

    with transaction.atomic():
        obj = get_object_or_404(queryset.select_for_update(), **lookup)
        name = describe(obj)

        if seen and obj.status != seen:
            messages.warning(
                request,
                f"{name} was already updated to {obj.get_status_display()}.",
            )
            return
        if not allowed(steps, obj.status, new):
            messages.error(request, f"{name} can't be changed that way.")
            return

        old_label = obj.get_status_display()
        obj.status = new
        try:
            if before_save:
                before_save(obj)
            obj.save()
        except ValidationError as error:
            transaction.set_rollback(True)
            messages.error(request, f"{name}: {' '.join(error.messages)}")
            return

        messages.success(
            request, f"{name}: {old_label} → {obj.get_status_display()}."
        )


@staff_area("restaurant")
@require_POST
def order_status(request, order_number):
    def before_save(order):
        if order.status == Order.Status.COMPLETED:
            # Cash is collected when the food is handed over.
            order.payment_status = Order.PaymentStatus.PAID
            if order.fulfillment_type == Order.FulfillmentType.DELIVERY:
                order.delivery_status = Order.DeliveryStatus.DELIVERED

    _change_status(
        request,
        Order.objects.all(),
        {"order_number": order_number},
        ORDER_STEPS,
        lambda o: f"Order {o.order_number[:12]}",
        before_save,
    )
    return _back(request, "dashboard:restaurant")


@staff_area("restaurant")
@require_POST
def table_status(request, booking_number):
    _change_status(
        request,
        TableReservation.objects.all(),
        {"booking_number": booking_number},
        TABLE_STEPS,
        lambda b: f"Table for {b.name} at {b.time:%H:%M}",
    )
    return _back(request, "dashboard:restaurant")


@staff_area("hotel")
@require_POST
def reservation_status(request, booking_number):
    today = timezone.localdate()

    def before_save(reservation):
        room = Room.objects.select_for_update().get(pk=reservation.room_id)
        if reservation.status == Reservation.Status.CHECKED_IN:
            if reservation.check_in > today:
                raise ValidationError("Guests can't check in before their arrival date.")
            if room.status == Room.Status.MAINTENANCE:
                raise ValidationError("This room is under maintenance.")
            room.status = Room.Status.OCCUPIED
            room.save(update_fields=["status", "updated_at"])
        elif reservation.status == Reservation.Status.CHECKED_OUT:
            if room.status == Room.Status.OCCUPIED:
                room.status = Room.Status.AVAILABLE
                room.save(update_fields=["status", "updated_at"])

    _change_status(
        request,
        Reservation.objects.select_related("room"),
        {"booking_number": booking_number},
        ROOM_STEPS,
        lambda r: f"Room {r.room.room_number} for {r.customer.get_full_name() or r.customer.username}",
        before_save,
    )
    return _back(request, "dashboard:hotel")
