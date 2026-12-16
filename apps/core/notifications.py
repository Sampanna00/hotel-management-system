"""
Emails to guests about their bookings and orders.

notify_received: right after a guest books a room or table or places an
order, a receipt with its reference number.

notify_guest: when staff change one. Only changes the guest needs to hear
about send an email: being confirmed, turned down or cancelled, and an
order moving along. Changes made with the guest in front of staff
(check-in, seated, completed...) don't.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

from apps.reservations.models import Reservation
from apps.restaurant.models import Order, TableReservation

logger = logging.getLogger(__name__)

R = Reservation.Status
T = TableReservation.Status
O = Order.Status
F = Order.FulfillmentType


def _room(reservation, old):
    when = f"{reservation.check_in:%a %d %b %Y} to {reservation.check_out:%a %d %b %Y}"
    room = f"Room {reservation.room.room_number}"
    if reservation.status == R.CONFIRMED:
        return ("Your room booking is confirmed",
                f"Good news: your booking for {room}, {when}, is confirmed. We look forward to welcoming you.")
    if reservation.status == R.REJECTED:
        return ("We couldn't accept your room booking",
                f"Sorry, we weren't able to accept your booking for {room}, {when}. "
                "Please try other dates or another room, or get in touch with us.")
    if reservation.status == R.CANCELLED:
        return ("Your room booking was cancelled",
                f"Your booking for {room}, {when}, has been cancelled by the hotel. "
                "Please get in touch with us if you have any questions.")
    return None


def _table(booking, old):
    when = f"{booking.date:%a %d %b %Y} at {booking.time:%H:%M}"
    party = f"{booking.guests} guest{'s' if booking.guests != 1 else ''}"
    if booking.status == T.CONFIRMED:
        return ("Your table is booked",
                f"Your table for {party} on {when} is confirmed. See you then!")
    if booking.status == T.CANCELLED and old == T.PENDING:
        return ("We couldn't book your table",
                f"Sorry, we can't take your table booking for {party} on {when}. "
                "Please try another time, or call us.")
    if booking.status == T.CANCELLED:
        return ("Your table booking was cancelled",
                f"Your table booking for {party} on {when} has been cancelled by the restaurant. "
                "Please call us if you have any questions.")
    return None


def _order(order, old):
    if order.status == O.PREPARING:
        return ("We're preparing your order",
                "Your order has been accepted and the kitchen is preparing it now.")
    if order.status == O.READY:
        if order.fulfillment_type == F.DELIVERY:
            text = "Your order is ready and will be on its way to you shortly."
        elif order.fulfillment_type == F.TAKEAWAY:
            text = "Your order is ready to collect from the restaurant."
        else:
            text = "Your order is ready and will be brought to your table."
        return ("Your order is ready", text)
    if order.status == O.CANCELLED:
        return ("Your order was cancelled",
                "Sorry, the restaurant had to cancel your order. "
                "Please call us if you have any questions.")
    return None


def _received(obj):
    """Subject, text and detail lines for a brand-new booking or order."""
    if isinstance(obj, Reservation):
        nights = (obj.check_out - obj.check_in).days
        return ("We've received your room booking",
                "Thanks for booking with us. Your request is with the front desk, and "
                "we'll email you again as soon as it's confirmed.",
                [f"Room {obj.room.room_number} ({obj.room.room_type.name})",
                 f"{obj.check_in:%a %d %b %Y} to {obj.check_out:%a %d %b %Y}, "
                 f"{nights} night{'s' if nights != 1 else ''}",
                 f"{obj.guests} guest{'s' if obj.guests != 1 else ''}",
                 f"Total: Rs. {obj.total_amount:,.0f}"])
    if isinstance(obj, TableReservation):
        return ("We've received your table request",
                "Thanks! The restaurant will check availability and email you "
                "once your table is confirmed.",
                [f"{obj.date:%a %d %b %Y} at {obj.time:%H:%M}",
                 f"{obj.guests} guest{'s' if obj.guests != 1 else ''}"])
    if isinstance(obj, Order):
        lines = [f"{item.quantity} x {item.item_name}  Rs. {item.line_total:,.0f}"
                 for item in obj.items.all()]
        if obj.delivery_fee:
            lines.append(f"Delivery  Rs. {obj.delivery_fee:,.0f}")
        lines += [f"Total: Rs. {obj.total_amount:,.0f} ({obj.get_payment_method_display()})",
                  obj.get_fulfillment_type_display()]
        return ("We've received your order",
                "Thanks for your order! We'll email you when the kitchen starts on it.",
                lines)
    return None


def _reference(obj):
    """Reference number and the page where the guest can see it."""
    if isinstance(obj, Order):
        return obj.order_number, reverse("restaurant:order_detail", args=[obj.order_number])
    return obj.booking_number, reverse("accounts:bookings")


def deliverable(email):
    """False for the reserved .example domain the demo guests use: mail sent
    there can only bounce, which hurts the sender's reputation."""
    domain = email.rpartition("@")[2].lower().rstrip(".")
    return bool(domain) and domain != "example" and not domain.endswith(".example")


def _send(request, obj, subject, text, details=()):
    customer = obj.customer
    if not customer.email or not deliverable(customer.email):
        return False
    number, link_url = _reference(obj)
    body = render_to_string("core/email/guest_update.txt", {
        "name": getattr(obj, "name", "") or customer.first_name or customer.username,
        "text": text,
        "details": details,
        "number": number,
        "link": request.build_absolute_uri(link_url),
    })
    try:
        send_mail(f"{subject} - ABC Hotel", body, settings.DEFAULT_FROM_EMAIL,
                  [customer.email], fail_silently=False)
    except Exception:
        logger.exception("Could not email user %s about %s", customer.pk, number)
        return False
    return True


def notify_received(request, obj):
    """
    Email the guest a receipt for a booking or order they just made.
    Returns True if sent. Never raises: the booking is already saved.
    """
    message = _received(obj)
    return bool(message) and _send(request, obj, *message)


def notify_guest(request, obj, old_status):
    """
    Email the guest about obj's new status, if it's one they should hear
    about. Returns True if an email was sent. Never raises: a mail problem
    must not undo or hide the staff member's change.
    """
    if isinstance(obj, Reservation):
        message = _room(obj, old_status)
    elif isinstance(obj, TableReservation):
        message = _table(obj, old_status)
    elif isinstance(obj, Order):
        message = _order(obj, old_status)
    else:
        return False
    return bool(message) and _send(request, obj, *message)
