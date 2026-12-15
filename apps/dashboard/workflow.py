"""
Which status changes staff may make from the dashboard, and the
button label for each. Anything not listed here is refused.
"""

from apps.reservations.models import Reservation
from apps.restaurant.models import Order, TableReservation

S = Order.Status
ORDER_STEPS = {
    S.PENDING: [(S.PREPARING, "Start preparing"), (S.CANCELLED, "Cancel")],
    S.PREPARING: [(S.READY, "Mark ready")],
    S.READY: [(S.COMPLETED, "Complete")],
}

T = TableReservation.Status
TABLE_STEPS = {
    T.PENDING: [(T.CONFIRMED, "Confirm"), (T.CANCELLED, "Decline")],
    T.CONFIRMED: [(T.SEATED, "Seated"), (T.NO_SHOW, "No-show"), (T.CANCELLED, "Cancel")],
    T.SEATED: [(T.COMPLETED, "Done")],
}

R = Reservation.Status
ROOM_STEPS = {
    R.PENDING: [(R.CONFIRMED, "Confirm"), (R.REJECTED, "Reject")],
    R.CONFIRMED: [(R.CHECKED_IN, "Check in"), (R.CANCELLED, "Cancel")],
    R.CHECKED_IN: [(R.CHECKED_OUT, "Check out")],
}


def actions(steps, status):
    """The (new_status, label) buttons to show for a record."""
    return steps.get(status, [])


def allowed(steps, current, new):
    return any(value == new for value, _ in steps.get(current, []))
