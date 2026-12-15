from django.utils import timezone

from apps.reservations.models import Reservation
from apps.restaurant.models import Order, TableReservation

from .access import can_use


def _waiting_counts(user):
    """How many things are waiting for staff, per dashboard tab."""
    today = timezone.localdate()
    counts = {}
    if can_use(user, "restaurant"):
        counts["orders"] = Order.objects.filter(status=Order.Status.PENDING).count()
        counts["tables"] = TableReservation.objects.filter(
            status=TableReservation.Status.PENDING, date__gte=today
        ).count()
    if can_use(user, "hotel"):
        counts["rooms"] = Reservation.objects.filter(
            status=Reservation.Status.PENDING, check_out__gt=today
        ).count()
    return counts


def staff(request):
    """
    Which staff boards the signed-in user may open (for the nav bar),
    and on dashboard pages, the counts shown on each tab.
    """
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"staff_hotel": False, "staff_restaurant": False}

    context = {
        "staff_hotel": can_use(user, "hotel"),
        "staff_restaurant": can_use(user, "restaurant"),
    }
    match = getattr(request, "resolver_match", None)
    if match and match.namespace == "dashboard" and (
        context["staff_hotel"] or context["staff_restaurant"]
    ):
        context["tab_counts"] = _waiting_counts(user)
    return context
