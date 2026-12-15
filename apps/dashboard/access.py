from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from apps.accounts.models import CustomUser

Role = CustomUser.Role


def can_use(user, area):
    """
    area is "hotel" or "restaurant". Administrators and superusers
    can use both.
    """
    if not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or user.role == Role.ADMIN:
        return True
    if area == "hotel":
        return user.role == Role.HOTEL_STAFF
    if area == "restaurant":
        return user.role == Role.RESTAURANT_STAFF
    return False


def is_staff_member(user):
    return can_use(user, "hotel") or can_use(user, "restaurant")


def staff_area(area):
    """Only staff for this area (or admins) may open the view."""
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not can_use(request.user, area):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator
