import datetime
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone


# ============================================================
# ORDER NUMBER GENERATOR
# ============================================================

def generate_order_number():
    """
    Generate a unique order reference.

    Example: ORD-A1B2C3D4E5F67890...
    """
    return f"ORD-{uuid.uuid4().hex.upper()}"


# ============================================================
# FOOD CATEGORY MODEL
# ============================================================

class FoodCategory(models.Model):
    """
    Represents restaurant food categories.

    Examples: Breakfast, Lunch, Dinner, Beverages.
    """

    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Food Category"
        verbose_name_plural = "Food Categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


# ============================================================
# MENU ITEM MODEL
# ============================================================

class MenuItem(models.Model):
    """
    Represents individual food and beverage items.
    """

    category = models.ForeignKey(
        FoodCategory,
        on_delete=models.PROTECT,
        related_name="menu_items"
    )

    name = models.CharField(
        max_length=150
    )

    description = models.TextField(
        blank=True
    )

    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00"))
        ]
    )

    image = models.ImageField(
        upload_to="menu_items/",
        blank=True,
        help_text="Upload an image of this food item."
    )

    is_available = models.BooleanField(
        default=True
    )

    is_featured = models.BooleanField(
        default=False,
        help_text="Show this dish on the home page (up to four)."
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Menu Item"
        verbose_name_plural = "Menu Items"
        ordering = ["category__name", "name"]

        constraints = [
            models.UniqueConstraint(
                fields=["category", "name"],
                name="unique_menu_item_per_category"
            ),

            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="menu_item_price_non_negative"
            ),
        ]

    def __str__(self):
        return self.name


# ============================================================
# RESTAURANT TABLE MODEL
# ============================================================

class RestaurantTable(models.Model):
    """
    Manages physical restaurant tables.
    """

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OCCUPIED = "OCCUPIED", "Occupied"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    table_number = models.CharField(
        max_length=20,
        unique=True
    )

    capacity = models.SmallIntegerField(
        default=2,
        validators=[
            MinValueValidator(1)
        ]
    )

    location = models.CharField(
        max_length=100,
        blank=True,
        help_text="Example: Indoor, Terrace, Window"
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AVAILABLE
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Restaurant Table"
        verbose_name_plural = "Restaurant Tables"
        ordering = ["table_number"]

        constraints = [
            models.CheckConstraint(
                condition=Q(capacity__gte=1),
                name="restaurant_table_capacity_positive"
            ),

            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "AVAILABLE",
                        "OCCUPIED",
                        "MAINTENANCE",
                    ]
                ),
                name="restaurant_table_status_valid"
            ),
        ]

    def __str__(self):
        return f"Table {self.table_number} ({self.capacity} seats)"


# ============================================================
# ORDER MODEL
# ============================================================

class Order(models.Model):
    """
    Represents a restaurant order.

    Supports:
    1. Dine-in
    2. Takeaway
    3. Home delivery
    """

    # --------------------------------------------------------
    # ORDER STATUS
    # --------------------------------------------------------

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PREPARING = "PREPARING", "Preparing"
        READY = "READY", "Ready"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    # --------------------------------------------------------
    # FULFILLMENT TYPE
    # --------------------------------------------------------

    class FulfillmentType(models.TextChoices):
        DINE_IN = "DINE_IN", "Dine In"
        TAKEAWAY = "TAKEAWAY", "Takeaway"
        DELIVERY = "DELIVERY", "Home Delivery"

    # --------------------------------------------------------
    # DELIVERY STATUS
    # --------------------------------------------------------

    class DeliveryStatus(models.TextChoices):
        NOT_REQUIRED = "NOT_REQUIRED", "Not Required"
        PENDING = "PENDING", "Pending"
        ASSIGNED = "ASSIGNED", "Assigned"
        PICKED_UP = "PICKED_UP", "Picked Up"
        OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY", "Out for Delivery"
        DELIVERED = "DELIVERED", "Delivered"
        FAILED = "FAILED", "Failed"

    # --------------------------------------------------------
    # PAYMENT METHOD
    # --------------------------------------------------------

    class PaymentMethod(models.TextChoices):
        CASH_ON_DELIVERY = "CASH_ON_DELIVERY", "Cash on Delivery"
        ONLINE = "ONLINE", "Online Payment"

    # --------------------------------------------------------
    # PAYMENT STATUS
    # --------------------------------------------------------

    class PaymentStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"
        REFUNDED = "REFUNDED", "Refunded"

    # --------------------------------------------------------
    # BASIC ORDER INFORMATION
    # --------------------------------------------------------

    order_number = models.CharField(
        max_length=36,
        unique=True,
        default=generate_order_number,
        editable=False
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="restaurant_orders"
    )

    # --------------------------------------------------------
    # ORDER FULFILLMENT
    # --------------------------------------------------------

    fulfillment_type = models.CharField(
        max_length=12,
        choices=FulfillmentType.choices,
        default=FulfillmentType.DINE_IN
    )


    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="orders"
    )

    # --------------------------------------------------------
    # DELIVERY INFORMATION
    # --------------------------------------------------------

    delivery_zone = models.ForeignKey(
        "restaurant.DeliveryZone",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="orders"
    )

    recipient_name = models.CharField(
        max_length=150,
        blank=True
    )

    delivery_phone = models.CharField(
        max_length=30,
        blank=True
    )

    delivery_address = models.TextField(
        blank=True
    )

    delivery_landmark = models.CharField(
        max_length=255,
        blank=True
    )

    # Snapshot of the delivery fee when the order is created.
    delivery_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False
    )

    delivery_status = models.CharField(
        max_length=24,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.NOT_REQUIRED
    )

    # --------------------------------------------------------
    # ORDER STATUS
    # --------------------------------------------------------

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    # --------------------------------------------------------
    # PAYMENT INFORMATION
    # --------------------------------------------------------

    payment_method = models.CharField(
        max_length=24,
        choices=PaymentMethod.choices,
        default=PaymentMethod.CASH_ON_DELIVERY
    )

    payment_status = models.CharField(
        max_length=16,
        choices=PaymentStatus.choices,
        default=PaymentStatus.PENDING
    )

    # --------------------------------------------------------
    # ORDER PRICING
    # --------------------------------------------------------

    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False
    )

    special_instructions = models.TextField(
        blank=True
    )

    # --------------------------------------------------------
    # TIMESTAMPS
    # --------------------------------------------------------

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    # MODEL CONFIGURATION
    class Meta:
        verbose_name = "Order"
        verbose_name_plural = "Orders"
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["status", "created_at"],
                name="order_status_created_idx"
            ),

            models.Index(
                fields=["fulfillment_type", "created_at"],
                name="order_fulfillment_created_idx"
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="order_total_non_negative"
            ),

            models.CheckConstraint(
                condition=Q(delivery_fee__gte=0),
                name="order_delivery_fee_nonnegative"
            ),

            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "PENDING",
                        "PREPARING",
                        "READY",
                        "COMPLETED",
                        "CANCELLED",
                    ]
                ),
                name="order_status_valid"
            ),

            models.CheckConstraint(
                condition=Q(
                    fulfillment_type__in=[
                        "DINE_IN",
                        "TAKEAWAY",
                        "DELIVERY",
                    ]
                ),
                name="order_fulfillment_valid"
            ),

            models.CheckConstraint(
                condition=Q(
                    delivery_status__in=[
                        "NOT_REQUIRED",
                        "PENDING",
                        "ASSIGNED",
                        "PICKED_UP",
                        "OUT_FOR_DELIVERY",
                        "DELIVERED",
                        "FAILED",
                    ]
                ),
                name="order_delivery_status_valid"
            ),

            models.CheckConstraint(
                condition=Q(
                    payment_method__in=[
                        "CASH_ON_DELIVERY",
                        "ONLINE",
                    ]
                ),
                name="order_payment_method_valid"
            ),

            models.CheckConstraint(
                condition=Q(
                    payment_status__in=[
                        "PENDING",
                        "PAID",
                        "FAILED",
                        "REFUNDED",
                    ]
                ),
                name="order_payment_status_valid"
            ),

            models.CheckConstraint(
                condition=(
                    # DINE_IN: requires a table and no delivery details
                    Q(
                        fulfillment_type="DINE_IN",
                        table__isnull=False,
                        delivery_zone__isnull=True,
                        delivery_fee=Decimal("0.00"),
                        delivery_status="NOT_REQUIRED",
                        recipient_name="",
                        delivery_phone="",
                        delivery_address="",
                        delivery_landmark="",
                    )
                    |
                    # TAKEAWAY: no table and no delivery details
                    Q(
                        fulfillment_type="TAKEAWAY",
                        table__isnull=True,
                        delivery_zone__isnull=True,
                        delivery_fee=Decimal("0.00"),
                        delivery_status="NOT_REQUIRED",
                        recipient_name="",
                        delivery_phone="",
                        delivery_address="",
                        delivery_landmark="",
                    )
                    |
                    # DELIVERY: requires delivery information and a valid status
                    Q(
                        fulfillment_type="DELIVERY",
                        table__isnull=True,
                        delivery_zone__isnull=False,
                        recipient_name__gt="",
                        delivery_phone__gt="",
                        delivery_address__gt="",
                        delivery_status__in=[
                            "PENDING",
                            "ASSIGNED",
                            "PICKED_UP",
                            "OUT_FOR_DELIVERY",
                            "DELIVERED",
                            "FAILED",
                        ],
                    )
                ),
                name="order_fulfillment_details_valid"
            ),
        ]

    # MODEL VALIDATION

    def clean(self):
        """
        Validate the selected fulfillment type and its fields.
        """

        super().clean()

        # FIX 2: set the initial delivery status here as well as in save().
        # Admin and ModelForms call full_clean() BEFORE save(), so without
        # this a new delivery order failed with
        # "Delivery orders must have a delivery status."
        if self._state.adding:
            if self.fulfillment_type == self.FulfillmentType.DELIVERY:
                if self.delivery_status == self.DeliveryStatus.NOT_REQUIRED:
                    self.delivery_status = self.DeliveryStatus.PENDING
            else:
                self.delivery_status = self.DeliveryStatus.NOT_REQUIRED

        errors = {}

        delivery_details = (
            self.recipient_name.strip(),
            self.delivery_phone.strip(),
            self.delivery_address.strip(),
            self.delivery_landmark.strip(),
        )

        has_delivery_details = any(delivery_details)

        # DINE-IN VALIDATION
        if self.fulfillment_type == self.FulfillmentType.DINE_IN:

            if not self.table_id:
                errors["table"] = (
                    "A restaurant table is required for dine-in orders."
                )

            if self.delivery_zone_id or has_delivery_details:
                errors["delivery_zone"] = (
                    "Delivery information cannot be provided "
                    "for dine-in orders."
                )

        # TAKEAWAY VALIDATION
        elif self.fulfillment_type == self.FulfillmentType.TAKEAWAY:

            if self.table_id:
                errors["table"] = (
                    "Takeaway orders cannot have a restaurant table."
                )

            if self.delivery_zone_id or has_delivery_details:
                errors["delivery_zone"] = (
                    "Delivery information cannot be provided "
                    "for takeaway orders."
                )

        # DELIVERY VALIDATION
        elif self.fulfillment_type == self.FulfillmentType.DELIVERY:

            if self.table_id:
                errors["table"] = (
                    "Delivery orders cannot be assigned to "
                    "restaurant tables."
                )

            if not self.delivery_zone_id:
                errors["delivery_zone"] = (
                    "A delivery zone is required."
                )

            elif self._state.adding and not self.delivery_zone.is_active:
                errors["delivery_zone"] = (
                    "The selected delivery zone is inactive."
                )

            if not self.recipient_name.strip():
                errors["recipient_name"] = (
                    "Recipient name is required."
                )

            if not self.delivery_phone.strip():
                errors["delivery_phone"] = (
                    "Delivery phone number is required."
                )

            if not self.delivery_address.strip():
                errors["delivery_address"] = (
                    "Delivery address is required."
                )

            if (
                self.delivery_status
                == self.DeliveryStatus.NOT_REQUIRED
            ):
                errors["delivery_status"] = (
                    "Delivery orders must have a delivery status."
                )

        if errors:
            raise ValidationError(errors)

    # ========================================================
    # ORDER SAVING
    # ========================================================

    def save(self, *args, **kwargs):
        """
        Capture delivery fee when creating an order.

        Fulfillment type, delivery zone and delivery fee
        become immutable after the order is created.
        """

        is_new = self._state.adding

        if is_new:

            if self.fulfillment_type == self.FulfillmentType.DELIVERY:

                if self.delivery_zone_id:
                    self.delivery_fee = (
                        self.delivery_zone.delivery_fee
                    )

                self.delivery_status = (
                    self.DeliveryStatus.PENDING
                )

            else:
                self.delivery_fee = Decimal("0.00")

                self.delivery_status = (
                    self.DeliveryStatus.NOT_REQUIRED
                )

        else:

            previous_order = (
                type(self).objects
                .only(
                    "fulfillment_type",
                    "delivery_zone_id",
                    "delivery_fee"
                )
                .get(pk=self.pk)
            )

            if (
                self.fulfillment_type
                != previous_order.fulfillment_type
            ):
                raise ValidationError(
                    "Fulfillment type cannot be changed "
                    "after an order is placed."
                )

            if (
                self.delivery_zone_id
                != previous_order.delivery_zone_id
            ):
                raise ValidationError(
                    "Delivery zone cannot be changed "
                    "after an order is placed."
                )

            # Preserve the original delivery fee.
            self.delivery_fee = previous_order.delivery_fee

        self.full_clean()

        result = super().save(*args, **kwargs)

        self.recalculate_total()

        return result

    # ========================================================
    # ORDER TOTAL CALCULATION
    # ========================================================

    def recalculate_total(self):
        """
        Calculate:

        Food subtotal + Delivery fee = Final order total
        """

        if not self.pk:
            return Decimal("0.00")

        # Begin with the delivery fee.
        total = self.delivery_fee or Decimal("0.00")

        # Add all food item subtotals.
        for item in self.items.all():
            total += item.quantity * item.unit_price

        type(self).objects.filter(
            pk=self.pk
        ).update(
            total_amount=total
        )

        self.total_amount = total

        return total

    # ========================================================
    # DELIVERY MINIMUM ORDER VALIDATION
    # ========================================================

    def validate_delivery_minimum(self):
        """
        Validate the delivery zone's minimum food subtotal.

        Call this during checkout after adding order items.
        """

        if self.fulfillment_type != self.FulfillmentType.DELIVERY:
            return

        if not self.delivery_zone_id:
            raise ValidationError(
                "A delivery zone is required."
            )

        food_subtotal = sum(
            (
                item.quantity * item.unit_price
                for item in self.items.all()
            ),
            Decimal("0.00")
        )

        minimum_amount = self.delivery_zone.minimum_order_amount

        if food_subtotal < minimum_amount:
            raise ValidationError(
                f"Minimum delivery order is Rs. {minimum_amount}. "
                f"Your food subtotal is Rs. {food_subtotal}."
            )

    def __str__(self):
        return self.order_number


# ============================================================
# ORDER ITEM MODEL
# ============================================================

class OrderItem(models.Model):
    """
    Represents an individual food item inside an order.

    Food name and price are saved as snapshots so historical
    orders are not affected by future menu changes.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items"
    )

    menu_item = models.ForeignKey(
        MenuItem,
        on_delete=models.PROTECT,
        related_name="order_items"
    )

    item_name = models.CharField(
        max_length=150,
        editable=False
    )

    quantity = models.SmallIntegerField(
        validators=[
            MinValueValidator(1)
        ]
    )

    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00"))
        ],
        editable=False
    )

    class Meta:
        verbose_name = "Order Item"
        verbose_name_plural = "Order Items"
        ordering = ["id"]

        constraints = [
            models.UniqueConstraint(
                fields=["order", "menu_item"],
                name="unique_menu_item_per_order"
            ),

            models.CheckConstraint(
                condition=Q(quantity__gte=1),
                name="order_item_quantity_positive"
            ),

            models.CheckConstraint(
                condition=Q(unit_price__gte=0),
                name="order_item_price_non_negative"
            ),
        ]

    @property
    def line_total(self):
        """
        Calculate the subtotal for this order item.
        Returns 0.00 for blank or unsaved rows (the admin renders an
        empty row as the "add another" template).
        """
        if self.quantity is None or self.unit_price is None:
            return Decimal("0.00")

        return self.quantity * self.unit_price

    def save(self, *args, **kwargs):
        """
        Save the order item and recalculate affected orders.
        """

        is_new = self._state.adding
        old_order_id = None
        old_menu_item_id = None

        if not is_new:
            previous = (
                type(self).objects
                .filter(pk=self.pk)
                .values("order_id", "menu_item_id")   # ← must be .values, not .values_list
                .first()
            )
            if previous:
                old_order_id = previous["order_id"]
                old_menu_item_id = previous["menu_item_id"]

        # Capture the original food details when first created.
        if is_new or old_menu_item_id != self.menu_item_id:
            self.item_name = self.menu_item.name
            self.unit_price = self.menu_item.price

        with transaction.atomic():

            super().save(*args, **kwargs)

            # Recalculate the previous order if the item moved.
            if old_order_id and old_order_id != self.order_id:
                previous_order = Order.objects.get(
                    pk=old_order_id
                )

                previous_order.recalculate_total()

            # Recalculate the current order.
            self.order.recalculate_total()

    def delete(self, *args, **kwargs):
        """
        Delete an order item and update its order total.
        """

        order = self.order

        with transaction.atomic():

            result = super().delete(*args, **kwargs)

            order.recalculate_total()

        return result

    def __str__(self):
        return f"{self.item_name} x {self.quantity}"
    
# ============================================================
# DELIVERY ZONE MODEL
# ============================================================

class DeliveryZone(models.Model):
    """
    Represents an area where ABC Hotel provides food delivery.

    Each zone can have its own delivery fee, minimum order
    amount and estimated delivery time.
    """

    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    delivery_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[
            MinValueValidator(Decimal("0.00"))
        ]
    )

    minimum_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[
            MinValueValidator(Decimal("0.00"))
        ],
        help_text="Minimum food subtotal required for delivery."
    )

    estimated_delivery_minutes = models.SmallIntegerField(
        default=45,
        validators=[
            MinValueValidator(1)
        ]
    )

    is_active = models.BooleanField(
        default=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Delivery Zone"
        verbose_name_plural = "Delivery Zones"
        ordering = ["name"]

        constraints = [
            models.CheckConstraint(
                condition=Q(delivery_fee__gte=0),
                name="delivery_zone_fee_nonnegative"
            ),

            models.CheckConstraint(
                condition=Q(minimum_order_amount__gte=0),
                name="delivery_zone_minimum_nonnegative"
            ),

            models.CheckConstraint(
                condition=Q(estimated_delivery_minutes__gte=1),
                name="delivery_zone_eta_positive"
            ),
        ]

    def __str__(self):
        return self.name

# ============================================================
# TABLE RESERVATION MODEL
# ============================================================

def generate_table_booking_number():
    """
    Generate a unique table booking reference.

    Example: TBL-A1B2C3D4E5F67890...
    """
    return f"TBL-{uuid.uuid4().hex.upper()}"


# Seating times offered to guests: lunch and dinner.
TABLE_TIME_SLOTS = (
    datetime.time(12, 0),
    datetime.time(13, 0),
    datetime.time(14, 0),
    datetime.time(18, 30),
    datetime.time(19, 30),
    datetime.time(20, 30),
    datetime.time(21, 30),
)


class TableReservation(models.Model):
    """
    A guest's request to hold a restaurant table.

    Staff confirm the request and may assign a specific table.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        SEATED = "SEATED", "Seated"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"
        NO_SHOW = "NO_SHOW", "No-show"

    # Statuses that take up seats for their time slot.
    ACTIVE_STATUSES = (
        Status.PENDING,
        Status.CONFIRMED,
        Status.SEATED,
    )

    MAX_GUESTS = 20

    booking_number = models.CharField(
        max_length=36,
        unique=True,
        default=generate_table_booking_number,
        editable=False
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="table_reservations"
    )

    # Contact details for this booking. They may differ from the
    # account, for example when booking for someone else.
    name = models.CharField(
        max_length=150
    )

    phone = models.CharField(
        max_length=30
    )

    date = models.DateField()

    time = models.TimeField()

    guests = models.SmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(MAX_GUESTS),
        ]
    )

    # Assigned by staff when confirming. Optional.
    table = models.ForeignKey(
        RestaurantTable,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservations"
    )

    notes = models.TextField(
        blank=True
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Table Reservation"
        verbose_name_plural = "Table Reservations"
        ordering = ["-date", "-time"]

        indexes = [
            models.Index(
                fields=["date", "time"],
                name="table_resv_slot_idx"
            ),
        ]

        constraints = [
            models.CheckConstraint(
                condition=Q(guests__gte=1) & Q(guests__lte=20),
                name="table_resv_guests_range"
            ),

            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "PENDING",
                        "CONFIRMED",
                        "SEATED",
                        "COMPLETED",
                        "CANCELLED",
                        "NO_SHOW",
                    ]
                ),
                name="table_resv_status_valid"
            ),

            # One active booking per guest for the same date and time.
            models.UniqueConstraint(
                fields=["customer", "date", "time"],
                condition=Q(status__in=["PENDING", "CONFIRMED", "SEATED"]),
                name="table_resv_one_active_per_slot"
            ),
        ]

    @property
    def starts_at(self):
        """The booking's date and time as an aware datetime."""
        return timezone.make_aware(
            datetime.datetime.combine(self.date, self.time)
        )

    def __str__(self):
        return (
            f"{self.name}, {self.guests} guest(s) on "
            f"{self.date:%Y-%m-%d} at {self.time:%H:%M}"
        )
