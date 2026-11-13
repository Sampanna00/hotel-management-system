from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


# ============================================================
# ROOM TYPE MODEL
# ============================================================

class RoomType(models.Model):
    """
    Represents different categories of hotel rooms.

    Examples:
    Standard, Deluxe, Suite, Presidential.
    """

    name = models.CharField(
        max_length=100,
        unique=True
    )

    description = models.TextField(
        blank=True
    )

    max_occupancy = models.SmallIntegerField(
        default=2,
        validators=[
            MinValueValidator(1)
        ],
        help_text="Maximum number of guests allowed."
    )

    amenities = models.TextField(
        blank=True,
        help_text="Example: Wi-Fi, Air Conditioning, TV, Mini Bar."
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
        verbose_name = "Room Type"
        verbose_name_plural = "Room Types"
        ordering = ["name"]

        constraints = [
            models.CheckConstraint(
                condition=Q(max_occupancy__gte=1),
                name="room_type_occupancy_positive"
            ),
        ]

    def __str__(self):
        return self.name


# ============================================================
# ROOM MODEL
# ============================================================

class Room(models.Model):
    """
    Represents an individual physical hotel room.
    """

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        OCCUPIED = "OCCUPIED", "Occupied"
        MAINTENANCE = "MAINTENANCE", "Maintenance"

    room_number = models.CharField(
        max_length=20,
        unique=True
    )

    room_type = models.ForeignKey(
        RoomType,
        on_delete=models.PROTECT,
        related_name="rooms"
    )

    description = models.TextField(
        blank=True
    )

    price_per_night = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0.00"))
        ]
    )

    image = models.ImageField(
        upload_to="rooms/",
        blank=True,
        help_text="Upload a photograph of this room."
    )

    floor = models.CharField(
        max_length=20,
        blank=True,
        help_text="Example: Ground, First, Second, Basement."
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
        verbose_name = "Room"
        verbose_name_plural = "Rooms"
        ordering = ["room_number"]

        constraints = [
            models.CheckConstraint(
                condition=Q(price_per_night__gte=0),
                name="room_price_non_negative"
            ),

            models.CheckConstraint(
                condition=Q(
                    status__in=[
                        "AVAILABLE",
                        "OCCUPIED",
                        "MAINTENANCE",
                    ]
                ),
                name="room_status_valid"
            ),
        ]

    def __str__(self):
        return f"Room {self.room_number} - {self.room_type.name}"
