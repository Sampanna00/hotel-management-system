from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.core.money import amount
from apps.core.notifications import notify_received
from apps.core.seo import menu_schema

from .cart import MAX_QUANTITY, Cart
from .forms import CheckoutForm, TableReservationForm
from .models import (
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    RestaurantTable,
    TableReservation,
)
from .rules import can_cancel_order, can_cancel_table

# A logged-out guest's form details, kept while they log in.
DRAFT_KEY = "table_draft"

FULL_MESSAGE = (
    "Sorry, we're fully booked at that time. "
    "Please choose another time or date."
)
DUPLICATE_MESSAGE = "You already have a table booked for that date and time."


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

    cart = Cart(request)
    for category in categories:
        for item in category.available_items:
            item.in_cart = cart.quantity_of(item.pk)

    lines, _ = cart.lines()
    return render(request, "restaurant/menu.html", {
        "categories": categories,
        "cart_lines": lines,
        "cart_subtotal": Cart.subtotal(lines),
        "schema": menu_schema(request, categories),
    })


class SlotFull(Exception):
    pass


def _create_reservation(user, data):
    """
    Save a booking if the time slot still has room.

    Locks the restaurant's tables so two guests can't take the
    last seats at the same moment. With no tables set up yet,
    bookings aren't limited.
    """
    with transaction.atomic():
        tables = list(
            RestaurantTable.objects
            .select_for_update()
            .exclude(status=RestaurantTable.Status.MAINTENANCE)
            .only("capacity")
        )

        if tables:
            capacity = sum(t.capacity for t in tables)
            booked = (
                TableReservation.objects
                .filter(
                    date=data["date"],
                    time=data["time"],
                    status__in=TableReservation.ACTIVE_STATUSES,
                )
                .aggregate(total=Sum("guests"))["total"]
                or 0
            )
            if booked + data["guests"] > capacity:
                raise SlotFull

        return TableReservation.objects.create(
            customer=user,
            name=data["name"],
            phone=data["phone"],
            date=data["date"],
            time=data["time"],
            guests=data["guests"],
            notes=data["notes"],
        )


def book_table(request):
    """
    The homepage form posts here. Logged-out guests keep their
    details, log in, and confirm on this page.
    """
    user = request.user

    if request.method == "POST":
        form = TableReservationForm(request.POST)

        if form.is_valid():
            if not user.is_authenticated:
                request.session[DRAFT_KEY] = form.to_session()
                messages.info(request, "Log in to hold your table. We've kept your details.")
                query = urlencode({"next": reverse("restaurant:book_table")})
                return redirect(f"{reverse('accounts:login')}?{query}")

            data = form.cleaned_data
            if TableReservation.objects.filter(
                customer=user,
                date=data["date"],
                time=data["time"],
                status__in=TableReservation.ACTIVE_STATUSES,
            ).exists():
                form.add_error(None, DUPLICATE_MESSAGE)
            else:
                try:
                    reservation = _create_reservation(user, data)
                except SlotFull:
                    form.add_error(None, FULL_MESSAGE)
                except IntegrityError:
                    # A second submit of the same booking raced the first.
                    form.add_error(None, DUPLICATE_MESSAGE)
                else:
                    request.session.pop(DRAFT_KEY, None)
                    notify_received(request, reservation)
                    messages.success(request, "Table request received. Thank you!")
                    return redirect(
                        "restaurant:table_confirmation",
                        booking_number=reservation.booking_number,
                    )
    else:
        initial = {"guests": 2}
        if user.is_authenticated:
            initial["name"] = user.get_full_name() or user.username
            initial["phone"] = user.phone_number
        initial.update(request.session.get(DRAFT_KEY, {}))
        form = TableReservationForm(initial=initial)

    return render(request, "restaurant/book_table.html", {"form": form})


@login_required
def table_confirmation(request, booking_number):
    reservation = get_object_or_404(
        TableReservation.objects.select_related("table"),
        booking_number=booking_number,
        customer=request.user,  # guests can only see their own bookings
    )
    return render(request, "restaurant/table_confirmation.html", {
        "reservation": reservation,
        "can_cancel": can_cancel_table(reservation),
    })


@login_required
@require_POST
def cancel_table(request, booking_number):
    with transaction.atomic():
        reservation = get_object_or_404(
            TableReservation.objects.select_for_update(),
            booking_number=booking_number,
            customer=request.user,
        )
        if can_cancel_table(reservation):
            reservation.status = TableReservation.Status.CANCELLED
            reservation.save(update_fields=["status", "updated_at"])
            messages.success(request, "Your table booking has been cancelled.")
        else:
            messages.error(
                request,
                "This booking can't be cancelled online. Please call the restaurant.",
            )
    return redirect("accounts:bookings")


# ============================================================
# FOOD ORDERING
# ============================================================

def _quantity(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _back(request, fallback):
    """Go back to a safe ?next= address, or the fallback."""
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(
        nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(nxt)
    return redirect(fallback)


def _wants_json(request):
    return "application/json" in request.headers.get("Accept", "")


@require_POST
def cart_add(request):
    """
    Add a dish. The menu page's script asks for JSON and updates the
    page in place; without JavaScript this redirects back instead.
    """
    item = get_object_or_404(
        MenuItem,
        pk=_quantity(request.POST.get("item"), 0),
        is_available=True,
        category__is_active=True,
    )
    cart = Cart(request)
    added = cart.quantity_of(item.pk) < MAX_QUANTITY
    if added:
        cart.add(item.pk, max(1, _quantity(request.POST.get("quantity"), 1)))
        message = f"Added {item.name} to your order."
    else:
        message = f"You can order up to {MAX_QUANTITY} of one dish online."

    if _wants_json(request):
        lines, _ = cart.lines()
        return JsonResponse({
            "added": added,
            "message": message,
            "in_cart": cart.quantity_of(item.pk),
            "count": cart.count,
            "subtotal": amount(Cart.subtotal(lines)),
        })

    if added:
        messages.success(request, message)
    else:
        messages.info(request, message)
    return _back(request, "restaurant:menu")


@require_POST
def cart_update(request):
    """
    Change a dish's quantity (0 removes it). The cart page's script
    asks for JSON and updates the page in place.
    """
    item_id = _quantity(request.POST.get("item"), 0)
    cart = Cart(request)
    cart.set(item_id, _quantity(request.POST.get("quantity"), 0))

    if _wants_json(request):
        lines, _ = cart.lines()
        line = next((l for l in lines if l.item.pk == item_id), None)
        return JsonResponse({
            "quantity": line.quantity if line else 0,
            "line_total": amount(line.total) if line else amount(0),
            "max_quantity": MAX_QUANTITY,
            "count": cart.count,
            "subtotal": amount(Cart.subtotal(lines)),
        })
    return _back(request, "restaurant:cart")


def cart_view(request):
    cart = Cart(request)
    lines, removed = cart.lines()
    if removed:
        messages.info(
            request,
            "Some dishes are no longer available and were removed from your order.",
        )
    return render(request, "restaurant/cart.html", {
        "lines": lines,
        "subtotal": Cart.subtotal(lines),
        "max_quantity": MAX_QUANTITY,
    })


def _place_order(user, lines, data):
    """
    Create the order and its items in one transaction. The models
    check the details and the delivery minimum; any problem rolls
    everything back and is raised as a ValidationError.
    """
    with transaction.atomic():
        order = Order(
            customer=user,
            fulfillment_type=data["fulfillment_type"],
            table=data["table"],
            delivery_zone=data["delivery_zone"],
            recipient_name=data["recipient_name"],
            delivery_phone=data["delivery_phone"],
            delivery_address=data["delivery_address"],
            delivery_landmark=data["delivery_landmark"],
            payment_method=Order.PaymentMethod.CASH_ON_DELIVERY,
            special_instructions=data["special_instructions"],
        )
        order.save()

        for line in lines:
            OrderItem.objects.create(
                order=order,
                menu_item=line.item,
                quantity=line.quantity,
            )

        order.validate_delivery_minimum()
        return order


@login_required
def checkout(request):
    cart = Cart(request)
    lines, removed = cart.lines()

    if not lines:
        messages.info(request, "Your order is empty. Add something from the menu first.")
        return redirect("restaurant:menu")

    if request.method == "POST":
        form = CheckoutForm(request.POST)

        if removed:
            # Something sold out while they were checking out.
            messages.error(
                request,
                "Some dishes are no longer available and were removed. "
                "Please check your order again.",
            )
            return redirect("restaurant:cart")

        if form.is_valid():
            try:
                order = _place_order(request.user, lines, form.cleaned_data)
            except ValidationError as error:
                for message in error.messages:
                    form.add_error(None, message)
            else:
                cart.clear()
                notify_received(request, order)
                messages.success(request, "Order placed. Thank you!")
                return redirect("restaurant:order_detail", order_number=order.order_number)
    else:
        user = request.user
        form = CheckoutForm(initial={
            "fulfillment_type": Order.FulfillmentType.TAKEAWAY,
            "recipient_name": user.get_full_name() or user.username,
            "delivery_phone": user.phone_number,
        })

    return render(request, "restaurant/checkout.html", {
        "form": form,
        "lines": lines,
        "subtotal": Cart.subtotal(lines),
    })


@login_required
def order_detail(request, order_number):
    order = get_object_or_404(
        Order.objects.select_related("table", "delivery_zone"),
        order_number=order_number,
        customer=request.user,  # guests can only see their own orders
    )
    items = list(order.items.all())
    return render(request, "restaurant/order_detail.html", {
        "order": order,
        "items": items,
        "subtotal": sum((i.line_total for i in items), 0),
        "can_cancel": can_cancel_order(order),
    })


@login_required
@require_POST
def cancel_order(request, order_number):
    with transaction.atomic():
        order = get_object_or_404(
            Order.objects.select_for_update(),
            order_number=order_number,
            customer=request.user,
        )
        if can_cancel_order(order):
            order.status = Order.Status.CANCELLED
            order.save()
            messages.success(request, "Your order has been cancelled.")
        else:
            messages.error(
                request,
                "The kitchen has already started on this order. Please call the restaurant.",
            )
    return redirect("restaurant:order_detail", order_number=order_number)
