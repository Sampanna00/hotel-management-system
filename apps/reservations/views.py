from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.core.notifications import notify_received
from apps.hotel.models import Room

from .forms import BookingForm
from .models import Reservation
from .rules import can_cancel

TAKEN_MESSAGE = (
    "Sorry, someone just booked this room for those dates. "
    "Please choose different dates or another room."
)


def _bookable_rooms():
    return (
        Room.objects
        .select_related("room_type")
        .filter(room_type__is_active=True)
        .exclude(status=Room.Status.MAINTENANCE)
    )


@login_required
def book(request, room_id):
    room = get_object_or_404(_bookable_rooms(), pk=room_id)

    if request.method == "POST":
        form = BookingForm(request.POST, room=room)

        if form.is_valid():
            data = form.cleaned_data
            try:
                with transaction.atomic():
                    reservation = Reservation(
                        customer=request.user,
                        room=room,
                        check_in=data["check_in"],
                        check_out=data["check_out"],
                        guests=data["guests"],
                        special_requests=data["special_requests"],
                        status=Reservation.Status.PENDING,
                    )
                    reservation.save()
            except ValidationError as e:
                if any("resv_room_no_overlap" in m for m in e.messages):
                    form.add_error(None, TAKEN_MESSAGE)
                else:
                    for message in e.messages:
                        form.add_error(None, message)
            except IntegrityError:
                # Someone booked the room between our check and our save.
                form.add_error(None, TAKEN_MESSAGE)
            else:
                notify_received(request, reservation)
                messages.success(request, "Booking received. Thank you!")
                return redirect(
                    "reservations:confirmation",
                    booking_number=reservation.booking_number,
                )
    else:
        try:
            guests = int(request.GET.get("guests", 2))
        except ValueError:
            guests = 2
        guests = max(1, min(guests, room.room_type.max_occupancy))

        form = BookingForm(
            initial={
                "check_in": request.GET.get("check_in", ""),
                "check_out": request.GET.get("check_out", ""),
                "guests": guests,
            },
            room=room,
        )

    return render(request, "reservations/book.html", {"room": room, "form": form})


@login_required
def confirmation(request, booking_number):
    reservation = get_object_or_404(
        Reservation.objects.select_related("room", "room__room_type"),
        booking_number=booking_number,
        customer=request.user,  # guests can only see their own bookings
    )
    return render(request, "reservations/confirmation.html", {
        "reservation": reservation,
        "can_cancel": can_cancel(reservation),
    })


@login_required
@require_POST
def cancel(request, booking_number):
    with transaction.atomic():
        reservation = get_object_or_404(
            Reservation.objects.select_for_update(),
            booking_number=booking_number,
            customer=request.user,
        )
        if can_cancel(reservation):
            reservation.status = Reservation.Status.CANCELLED
            reservation.save()
            messages.success(request, "Your booking has been cancelled.")
        else:
            messages.error(
                request,
                "This booking can't be cancelled online. Please contact the hotel.",
            )
    return redirect("accounts:bookings")