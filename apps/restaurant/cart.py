"""
The guest's food order before checkout, kept in their session.

Only menu item ids and quantities are stored. Names and prices are
always read fresh from the menu, so a price change shows up straight
away and an item taken off the menu drops out of the cart.
"""

from dataclasses import dataclass
from decimal import Decimal

from .models import MenuItem

SESSION_KEY = "cart"
MAX_QUANTITY = 20


@dataclass
class CartLine:
    item: MenuItem
    quantity: int

    @property
    def total(self):
        return self.item.price * self.quantity


class Cart:
    def __init__(self, request):
        self.session = request.session
        raw = self.session.get(SESSION_KEY) or {}
        self.data = {}
        for key, qty in raw.items():
            try:
                self.data[str(int(key))] = max(0, min(int(qty), MAX_QUANTITY))
            except (TypeError, ValueError):
                continue
        self.data = {k: q for k, q in self.data.items() if q > 0}

    def _save(self):
        self.session[SESSION_KEY] = self.data
        self.session.modified = True

    def add(self, item_id, quantity=1):
        key = str(item_id)
        self.data[key] = min(self.data.get(key, 0) + quantity, MAX_QUANTITY)
        self._save()

    def set(self, item_id, quantity):
        key = str(item_id)
        if quantity <= 0:
            self.data.pop(key, None)
        else:
            self.data[key] = min(quantity, MAX_QUANTITY)
        self._save()

    def clear(self):
        self.data = {}
        self.session.pop(SESSION_KEY, None)

    def quantity_of(self, item_id):
        return self.data.get(str(item_id), 0)

    @property
    def count(self):
        return sum(self.data.values())

    def __bool__(self):
        return bool(self.data)

    def lines(self):
        """
        Return (lines, removed) where removed counts items that are
        no longer on the menu. Those are dropped from the cart.
        """
        if not self.data:
            return [], 0

        items = (
            MenuItem.objects
            .select_related("category")
            .filter(
                pk__in=[int(k) for k in self.data],
                is_available=True,
                category__is_active=True,
            )
            .order_by("category__name", "name")
        )
        lines = [CartLine(item, self.data[str(item.pk)]) for item in items]

        removed = len(self.data) - len(lines)
        if removed:
            self.data = {str(line.item.pk): line.quantity for line in lines}
            self._save()

        return lines, removed

    @staticmethod
    def subtotal(lines):
        return sum((line.total for line in lines), Decimal("0.00"))
