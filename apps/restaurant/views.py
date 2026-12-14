from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import TableReservationForm
from .models import FoodCategory, MenuItem, RestaurantTable, TableReservation
from .rules import can_cancel_table

# A logged-out guest's form details, kept while they log in.
DRAFT_KEY = "table_draft"

FULL_MESSAGE = (
    "Sorry, we're fully booked at that time. "
    "Please choose another time or date."
)
DUPLICATE_MESSAGE = "You already have a table booked for that date and time."


def menu(request):
    available = MenuItem.objects.filter(is_available=True).order_by("name")

    categories = (
        FoodCategory.objects
        .filter(is_active=True)
        .prefetch_related(
            Prefetch("menu_items", queryset=available, to_attr="available_items")
        )
        .order_by("name")
    )

    # Hide categories that have nothing available right now.
    categories = [c for c in categories if c.available_items]

    return render(request, "restaurant/menu.html", {"categories": categories})


class SlotFull(Exception):
    pass


def _create_reservation(user, data):
    """
    Save a booking if the time slot still has room.

    Locks the restaurant's tables so two guests can't take the
    last seats at the same moment. With no tables set up yet,
    bookings aren't limited.
    """
    with transaction.atomic():
        tables = list(
            RestaurantTable.objects
            .select_for_update()
            .exclude(status=RestaurantTable.Status.MAINTENANCE)
            .only("capacity")
        )

        if tables:
            capacity = sum(t.capacity for t in tables)
            booked = (
                TableReservation.objects
                .filter(
                    date=data["date"],
                    time=data["time"],
                    status__in=TableReservation.ACTIVE_STATUSES,
                )
                .aggregate(total=Sum("guests"))["total"]
                or 0
            )
            if booked + data["guests"] > capacity:
                raise SlotFull

        return TableReservation.objects.create(
            customer=user,
            name=data["name"],
            phone=data["phone"],
            date=data["date"],
            time=data["time"],
            guests=data["guests"],
            notes=data["notes"],
        )


def book_table(request):
    """
    The homepage form posts here. Logged-out guests keep their
    details, log in, and confirm on this page.
    """
    user = request.user

    if request.method == "POST":
        form = TableReservationForm(request.POST)

        if form.is_valid():
            if not user.is_authenticated:
                request.session[DRAFT_KEY] = form.to_session()
                messages.info(request, "Log in to hold your table. We've kept your details.")
                query = urlencode({"next": reverse("restaurant:book_table")})
                return redirect(f"{reverse('accounts:login')}?{query}")

            data = form.cleaned_data
            if TableReservation.objects.filter(
                customer=user,
                date=data["date"],
                time=data["time"],
                status__in=TableReservation.ACTIVE_STATUSES,
            ).exists():
                form.add_error(None, DUPLICATE_MESSAGE)
            else:
                try:
                    reservation = _create_reservation(user, data)
                except SlotFull:
                    form.add_error(None, FULL_MESSAGE)
                except IntegrityError:
                    # A second submit of the same booking raced the first.
                    form.add_error(None, DUPLICATE_MESSAGE)
                else:
                    request.session.pop(DRAFT_KEY, None)
                    messages.success(request, "Table request received. Thank you!")
                    return redirect(
                        "restaurant:table_confirmation",
                        booking_number=reservation.booking_number,
                    )
    else:
        initial = {"guests": 2}
        if user.is_authenticated:
            initial["name"] = user.get_full_name() or user.username
            initial["phone"] = user.phone_number
        initial.update(request.session.get(DRAFT_KEY, {}))
        form = TableReservationForm(initial=initial)

    return render(request, "restaurant/book_table.html", {"form": form})


@login_required
def table_confirmation(request, booking_number):
    reservation = get_object_or_404(
        TableReservation.objects.select_related("table"),
        booking_number=booking_number,
        customer=request.user,  # guests can only see their own bookings
    )
    return render(request, "restaurant/table_confirmation.html", {
        "reservation": reservation,
        "can_cancel": can_cancel_table(reservation),
    })


@login_required
@require_POST
def cancel_table(request, booking_number):
    with transaction.atomic():
        reservation = get_object_or_404(
            TableReservation.objects.select_for_update(),
            booking_number=booking_number,
            customer=request.user,
        )
        if can_cancel_table(reservation):
            reservation.status = TableReservation.Status.CANCELLED
            reservation.save(update_fields=["status", "updated_at"])
            messages.success(request, "Your table booking has been cancelled.")
        else:
            messages.error(
                request,
                "This booking can't be cancelled online. Please call the restaurant.",
            )
    return redirect("accounts:bookings")
