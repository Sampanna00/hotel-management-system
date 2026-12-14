from django.utils import timezone

from .models import TableReservation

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
