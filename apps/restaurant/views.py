from django.db.models import Prefetch
from django.shortcuts import render

from .models import FoodCategory, MenuItem


def menu(request):
    available = MenuItem.objects.filter(is_available=True).order_by("name")

    categories = (
        FoodCategory.objects
        .filter(is_active=True)
        .prefetch_related(
            Prefetch("menu_items", queryset=available, to_attr="available_items")
        )
        .order_by("name")
    )

    # Hide categories that have nothing available right now.
    categories = [c for c in categories if c.available_items]

    return render(request, "restaurant/menu.html", {"categories": categories})
