from django.utils import timezone

from .models import Reservation

CANCELLABLE_STATUSES = (
    Reservation.Status.PENDING,
    Reservation.Status.CONFIRMED,
)


def can_cancel(reservation):
    """A guest may cancel an upcoming pending or confirmed booking."""
    return (
        reservation.status in CANCELLABLE_STATUSES
        and reservation.check_in >= timezone.localdate()
    )