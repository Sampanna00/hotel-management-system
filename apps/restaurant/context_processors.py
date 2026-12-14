from .cart import SESSION_KEY


def cart(request):
    """How many dishes are in the guest's order, for the nav bar."""
    session = getattr(request, "session", None)
    raw = session.get(SESSION_KEY) if session is not None else None
    count = 0
    if raw:
        for qty in raw.values():
            try:
                count += max(0, int(qty))
            except (TypeError, ValueError):
                pass
    return {"cart_count": count}
