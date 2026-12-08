import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    DateRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Func, Q


# ============================================================
# BOOKING NUMBER GENERATOR
# ============================================================

def generate_booking_number():
    """
    Generate a unique booking reference.

    Example: BOOK-A1B2C3D4E5F67890...
    """
    return f"BOOK-{uuid.uuid4().hex.upper()}"


# ============================================================
# POSTGRESQL DATE RANGE EXPRESSION
# ============================================================

class DateRange(Func):
    """
    Construct a PostgreSQL date range using two DateField values.

    The default RangeBoundary creates a [) range:
    check-in inclusive, check-out exclusive.
    """

    function = "DATERANGE"
    output_field = DateRangeField()


# ============================================================
# RESERVATION MODEL
# ============================================================

class Reservation(models.Model):
    """
    Represents a customer's hotel room reservation.

    Prevents overlapping active reservations for the same room
    through a PostgreSQL exclusion constraint.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CHECKED_IN = "CHECKED_IN", "Checked In"
        CHECKED_OUT = "CHECKED_OUT", "Checked Out"
        CANCELLED = "CANCELLED", "Cancelled"
        REJECTED = "REJECTED", "Rejected"

    # Statuses that hold a room. Same set the exclusion constraint uses.
    ACTIVE_STATUSES = (
        Status.PENDING,
        Status.CONFIRMED,
        Status.CHECKED_IN,
    )

    booking_number = models.CharField(
        max_length=37,
        unique=True,
        default=generate_booking_number,
        editable=False
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reservations"
    )

    room = models.ForeignKey(
        "hotel.Room",
        on_delete=models.PROTECT,
        related_name="reservations"
    )

    check_in = models.DateField()

    check_out = models.DateField()

    guests = models.SmallIntegerField(
        validators=[
            MinValueValidator(1)
        ]
    )

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    # Preserve the nightly rate at booking time.
    price_per_night = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False
    )

    # Calculated from the booking duration and saved rate.
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
        editable=False
    )

    special_requests = models.TextField(
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        verbose_name = "Reservation"
        verbose_name_plural = "Reservations"
        ordering = ["-created_at"]

        indexes = [
            models.Index(
                fields=["customer", "-created_at"],
                name="resv_customer_created_idx"
            )
        ]

        constraints = [
            # Check-out must be after check-in.
            models.CheckConstraint(
                condition=Q(check_out__gt=F("check_in")),
                name="resv_dates_valid"
            ),

            # At least one guest is required.
            models.CheckConstraint(
                condition=Q(guests__gte=1),
                name="resv_guests_positive"
            ),

            # Reservation price cannot be negative.
            models.CheckConstraint(
                condition=Q(price_per_night__gte=0),
                name="resv_price_nonnegative"
            ),

            # Reservation total cannot be negative.
            models.CheckConstraint(
                condition=Q(total_amount__gte=0),
                name="resv_total_nonnegative"
            ),

            # Only our defined statuses are permitted.
            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "PENDING",
                        "CONFIRMED",
                        "CHECKED_IN",
                        "CHECKED_OUT",
                        "CANCELLED",
                        "REJECTED",
                    ]
                ),
                name="resv_status_valid"
            ),

            # Prevent overlapping active reservations
            # for the same room.
            ExclusionConstraint(
                name="resv_room_no_overlap",

                expressions=[
                    (
                        DateRange(
                            "check_in",
                            "check_out",
                            RangeBoundary()
                        ),
                        RangeOperators.OVERLAPS
                    ),

                    (
                        "room",
                        RangeOperators.EQUAL
                    ),
                ],

                condition=Q(
                    status__in=[
                        "PENDING",
                        "CONFIRMED",
                        "CHECKED_IN",
                    ]
                ),

                index_type="GIST"
            ),
        ]

    # --------------------------------------------------------
    # HELPER: VALUES CURRENTLY STORED IN THE DATABASE
    # --------------------------------------------------------

    def _previous_values(self):
        """
        Return the saved room, guests and status for an existing
        reservation, or None for a new one.
        """
        if self._state.adding or not self.pk:
            return None

        return (
            type(self).objects
            .filter(pk=self.pk)
            .values("room_id", "guests", "status")
            .first()
        )

    # --------------------------------------------------------
    # MODEL VALIDATION
    # --------------------------------------------------------

    def clean(self):
        """
        Validate dates, room capacity and room condition.
        """

        super().clean()

        errors = {}

        # Validate booking dates.
        if self.check_in and self.check_out:
            if self.check_out <= self.check_in:
                errors["check_out"] = (
                    "Check-out must be after check-in."
                )


        previous = self._previous_values()

        needs_room_check = (
            self.room_id
            and self.guests is not None
            and self.status in self.ACTIVE_STATUSES
            and (
                previous is None
                or previous["room_id"] != self.room_id
                or previous["guests"] != self.guests
                or previous["status"] not in self.ACTIVE_STATUSES
            )
        )

        if needs_room_check:

            room = self.room

            if self.guests > room.room_type.max_occupancy:
                errors["guests"] = (
                    f"This room allows a maximum of "
                    f"{room.room_type.max_occupancy} guests."
                )

            if room.status == room.Status.MAINTENANCE:
                errors["room"] = (
                    "This room is currently under maintenance."
                )

        if errors:
            raise ValidationError(errors)

    # --------------------------------------------------------
    # AUTOMATIC PRICE AND TOTAL CALCULATION
    # --------------------------------------------------------

    def save(self, *args, **kwargs):
        """
        Capture room price when the reservation is created (or when its
        room is changed). Recalculate the total whenever dates change.
        """

        is_new = self._state.adding

        if self.room_id:

            if is_new:
                # Capture the room's current nightly price once.
                self.price_per_night = self.room.price_per_night

            else:

                previous = self._previous_values()

                if previous and previous["room_id"] != self.room_id:
                    self.price_per_night = self.room.price_per_night

        # Calculate the number of nights.
        if (
            self.check_in
            and self.check_out
            and self.check_out > self.check_in
        ):
            number_of_nights = (
                self.check_out - self.check_in
            ).days

            self.total_amount = (
                self.price_per_night * number_of_nights
            )

        # Run field, model and database constraint validation.
        self.full_clean()

        return super().save(*args, **kwargs)

    # --------------------------------------------------------
    # HELPER PROPERTIES
    # --------------------------------------------------------

    @property
    def number_of_nights(self):
        """
        Return the total number of booked nights.
        """
        if not self.check_in or not self.check_out:
            return 0

        return (self.check_out - self.check_in).days

    def __str__(self):
        return self.booking_number