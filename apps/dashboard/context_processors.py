from .access import can_use


def staff(request):
    """Which staff boards the signed-in user may open, for the nav bar."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {"staff_hotel": False, "staff_restaurant": False}
    return {
        "staff_hotel": can_use(user, "hotel"),
        "staff_restaurant": can_use(user, "restaurant"),
    }
