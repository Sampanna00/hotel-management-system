import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, UpdateView

from apps.core.notifications import notify_guest
from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import FoodCategory, MenuItem, Order, TableReservation

from .access import can_use, staff_area
from .forms import FoodCategoryForm, MenuItemForm, RoomForm, RoomTypeForm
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

    return render(request, "dashboard/restaurant.html", {
        "columns": columns,
        "finished_today": finished_today,
        "today": today,
    })


UPCOMING_DAYS = 14


@staff_area("restaurant")
def tables(request):
    today = timezone.localdate()
    day = _picked_date(request)
    bookings = list(
        TableReservation.objects
        .filter(date=day)
        .select_related("table", "customer")
        .order_by("time", "created_at")
    )
    for b in bookings:
        b.actions = actions(TABLE_STEPS, b.status)

    # Every booking still waiting for a reply, whatever its date,
    # so a request for next week isn't missed.
    waiting = list(
        TableReservation.objects
        .filter(date__gte=today, status=TableReservation.Status.PENDING)
        .select_related("table", "customer")
        .order_by("date", "time")
    )
    for b in waiting:
        b.actions = actions(TABLE_STEPS, b.status)

    # How busy each of the next 14 days is.
    last = today + datetime.timedelta(days=UPCOMING_DAYS - 1)
    per_day = {
        row["date"]: row
        for row in (
            TableReservation.objects
            .filter(
                date__range=(today, last),
                status__in=TableReservation.ACTIVE_STATUSES,
            )
            .values("date")
            .annotate(
                count=Count("pk"),
                seats=Sum("guests"),
                waiting=Count("pk", filter=Q(status=TableReservation.Status.PENDING)),
            )
        )
    }
    upcoming = []
    for offset in range(UPCOMING_DAYS):
        date = today + datetime.timedelta(days=offset)
        row = per_day.get(date, {})
        upcoming.append({
            "date": date,
            "count": row.get("count", 0),
            "seats": row.get("seats", 0),
            "waiting": row.get("waiting", 0),
        })

    return render(request, "dashboard/tables.html", {
        "today": today,
        "day": day,
        "waiting": waiting,
        "upcoming": upcoming,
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

        old_status, old_label = obj.status, obj.get_status_display()
        obj.status = new
        try:
            if before_save:
                before_save(obj)
            obj.save()
        except ValidationError as error:
            transaction.set_rollback(True)
            messages.error(request, f"{name}: {' '.join(error.messages)}")
            return

    # Saved for good; now tell the guest, outside the transaction so a
    # slow or failing mail server can't hold locks or undo the change.
    emailed = notify_guest(request, obj, old_status)
    messages.success(
        request,
        f"{name}: {old_label} → {obj.get_status_display()}."
        + (" The guest has been emailed." if emailed else ""),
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
    return _back(request, "dashboard:tables")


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


# ============================================================
# MANAGING THE MENU AND ROOMS
# ============================================================

class AreaRequiredMixin:
    """Class-based version of staff_area for the add/edit pages."""

    area = None

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not can_use(request.user, self.area):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class ManageFormView(AreaRequiredMixin):
    """Shared add/edit page: one template, a title and a way back."""

    template_name = "dashboard/form.html"
    list_url = None
    noun = None

    def get_success_url(self):
        return reverse(self.list_url)

    def form_valid(self, form):
        verb = "updated" if form.instance.pk else "added"
        response = super().form_valid(form)
        messages.success(self.request, f"{self.noun.capitalize()} “{self.object}” {verb}.")
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        editing = bool(getattr(self, "object", None) and self.object.pk)
        context.update({
            "today": timezone.localdate(),
            "title": f"Edit {self.noun}" if editing else f"Add {self.noun}",
            "back_url": reverse(self.list_url),
        })
        return context


# ── Restaurant: menu ──

@staff_area("restaurant")
def menu_manage(request):
    categories = (
        FoodCategory.objects
        .prefetch_related(Prefetch("menu_items", queryset=MenuItem.objects.order_by("name")))
        .order_by("name")
    )
    return render(request, "dashboard/menu.html", {
        "today": timezone.localdate(),
        "categories": categories,
    })


@staff_area("restaurant")
@require_POST
def menu_item_toggle(request, pk):
    item = get_object_or_404(MenuItem, pk=pk)
    item.is_available = not item.is_available
    item.save(update_fields=["is_available", "updated_at"])
    state = "back on the menu" if item.is_available else "marked sold out"
    messages.success(request, f"{item.name} {state}.")
    return redirect(f"{reverse('dashboard:menu')}#item-{item.pk}")


class MenuItemCreate(ManageFormView, CreateView):
    area = "restaurant"
    model = MenuItem
    form_class = MenuItemForm
    list_url = "dashboard:menu"
    noun = "dish"

    def get_initial(self):
        return {"category": self.request.GET.get("category")}


class MenuItemEdit(ManageFormView, UpdateView):
    area = "restaurant"
    model = MenuItem
    form_class = MenuItemForm
    list_url = "dashboard:menu"
    noun = "dish"


class CategoryCreate(ManageFormView, CreateView):
    area = "restaurant"
    model = FoodCategory
    form_class = FoodCategoryForm
    list_url = "dashboard:menu"
    noun = "category"


class CategoryEdit(ManageFormView, UpdateView):
    area = "restaurant"
    model = FoodCategory
    form_class = FoodCategoryForm
    list_url = "dashboard:menu"
    noun = "category"


# ── Hotel: rooms ──

@staff_area("hotel")
def rooms_manage(request):
    return render(request, "dashboard/rooms.html", {
        "today": timezone.localdate(),
        "room_types": RoomType.objects.annotate(room_count=Count("rooms")).order_by("name"),
        "rooms": Room.objects.select_related("room_type").order_by("room_number"),
    })


class RoomCreate(ManageFormView, CreateView):
    area = "hotel"
    model = Room
    form_class = RoomForm
    list_url = "dashboard:rooms"
    noun = "room"


class RoomEdit(ManageFormView, UpdateView):
    area = "hotel"
    model = Room
    form_class = RoomForm
    list_url = "dashboard:rooms"
    noun = "room"


class RoomTypeCreate(ManageFormView, CreateView):
    area = "hotel"
    model = RoomType
    form_class = RoomTypeForm
    list_url = "dashboard:rooms"
    noun = "room type"


class RoomTypeEdit(ManageFormView, UpdateView):
    area = "hotel"
    model = RoomType
    form_class = RoomTypeForm
    list_url = "dashboard:rooms"
    noun = "room type"
