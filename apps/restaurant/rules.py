from django.utils import timezone

from .models import Order, TableReservation

CANCELLABLE_STATUSES = (
    TableReservation.Status.PENDING,
    TableReservation.Status.CONFIRMED,
)


def can_cancel_table(reservation):
    """A guest may cancel a pending or confirmed booking before it starts."""
    return (
        reservation.status in CANCELLABLE_STATUSES
        and reservation.starts_at > timezone.now()
    )


def can_cancel_order(order):
    """A guest may cancel a food order until the kitchen starts on it."""
    return order.status == Order.Status.PENDING
