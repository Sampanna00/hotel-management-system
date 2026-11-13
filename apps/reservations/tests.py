
from datetime import date
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.hotel.models import Room, RoomType

from .models import Reservation


class ReservationModelTests(TestCase):
    """
    Automated tests for hotel reservations.

    Covers booking dates, room availability, guest capacity,
    pricing snapshots, cancellation and database constraints.
    """

    def setUp(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]

        self.user = User.objects.create_user(
            username=f"reservation_test_{suffix}",
            email=f"reservation_test_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )

        self.room_type = RoomType.objects.create(
            name=f"Reservation Deluxe {suffix}",
            max_occupancy=3,
        )

        self.room = Room.objects.create(
            room_number=f"RES-{suffix}",
            room_type=self.room_type,
            price_per_night=Decimal("3500.00"),
            status=Room.Status.AVAILABLE,
        )

    # ---------------------------------------------------------
    # HELPER METHODS
    # ---------------------------------------------------------

    def create_reservation(self, **kwargs):
        data = {
            "customer": self.user,
            "room": self.room,
            "check_in": date(2030, 1, 10),
            "check_out": date(2030, 1, 13),
            "guests": 2,
        }

        data.update(kwargs)

        return Reservation.objects.create(**data)

    def assert_database_rejects(self, operation):
        """
        Verify that a database constraint rejects an operation.
        """
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                operation()

    # ---------------------------------------------------------
    # RESERVATION CREATION AND PRICING
    # ---------------------------------------------------------

    def test_reservation_creation_and_price_calculation(self):
        reservation = self.create_reservation()

        self.assertEqual(reservation.number_of_nights, 3)
        self.assertEqual(
            reservation.price_per_night,
            Decimal("3500.00"),
        )
        self.assertEqual(
            reservation.total_amount,
            Decimal("10500.00"),
        )
        self.assertEqual(
            reservation.status,
            Reservation.Status.PENDING,
        )

        self.assertTrue(
            reservation.booking_number.startswith("BOOK-")
        )

    def test_room_price_snapshot_is_preserved(self):
        reservation = self.create_reservation()

        # Change the room's current price.
        self.room.price_per_night = Decimal("5000.00")
        self.room.save()

        # Updating the existing reservation must not change
        # its originally captured nightly price.
        reservation.special_requests = "Late check-in requested"
        reservation.save()

        reservation.refresh_from_db()

        self.assertEqual(
            reservation.price_per_night,
            Decimal("3500.00"),
        )
        self.assertEqual(
            reservation.total_amount,
            Decimal("10500.00"),
        )

    def test_total_recalculates_when_booking_dates_change(self):
        reservation = self.create_reservation()

        reservation.check_out = date(2030, 1, 14)
        reservation.save()

        reservation.refresh_from_db()

        self.assertEqual(reservation.number_of_nights, 4)
        self.assertEqual(
            reservation.total_amount,
            Decimal("14000.00"),
        )

    # ---------------------------------------------------------
    # DATE VALIDATION
    # ---------------------------------------------------------

    def test_check_out_must_be_after_check_in(self):
        with self.assertRaises(ValidationError):
            self.create_reservation(
                check_in=date(2030, 1, 15),
                check_out=date(2030, 1, 15),
            )

    def test_database_rejects_invalid_reservation_dates(self):
        reservation = self.create_reservation()

        self.assert_database_rejects(
            lambda: Reservation.objects.filter(
                pk=reservation.pk
            ).update(
                check_out=reservation.check_in
            )
        )

    # ---------------------------------------------------------
    # GUEST CAPACITY AND ROOM CONDITION
    # ---------------------------------------------------------

    def test_guest_count_cannot_exceed_room_capacity(self):
        with self.assertRaises(ValidationError):
            self.create_reservation(guests=4)

    def test_room_under_maintenance_cannot_be_reserved(self):
        self.room.status = Room.Status.MAINTENANCE
        self.room.save()

        with self.assertRaises(ValidationError):
            self.create_reservation()

    def test_database_rejects_zero_guests(self):
        reservation = self.create_reservation()

        self.assert_database_rejects(
            lambda: Reservation.objects.filter(
                pk=reservation.pk
            ).update(guests=0)
        )

    # ---------------------------------------------------------
    # OVERLAPPING RESERVATION TESTS
    # ---------------------------------------------------------

    def test_database_prevents_overlapping_reservations(self):
        self.create_reservation(
            check_in=date(2030, 1, 10),
            check_out=date(2030, 1, 15),
        )

        # bulk_create intentionally bypasses model.save()
        # and full_clean(), so this tests PostgreSQL's
        # exclusion constraint directly.
        conflicting_reservation = Reservation(
            customer=self.user,
            room=self.room,
            check_in=date(2030, 1, 12),
            check_out=date(2030, 1, 17),
            guests=2,
        )

        self.assert_database_rejects(
            lambda: Reservation.objects.bulk_create(
                [conflicting_reservation]
            )
        )

    def test_consecutive_reservations_are_allowed(self):
        first_reservation = self.create_reservation(
            check_in=date(2030, 1, 10),
            check_out=date(2030, 1, 12),
        )

        second_reservation = self.create_reservation(
            check_in=date(2030, 1, 12),
            check_out=date(2030, 1, 15),
        )

        self.assertEqual(
            first_reservation.check_out,
            second_reservation.check_in,
        )

        self.assertEqual(
            Reservation.objects.count(),
            2,
        )

    def test_cancelling_reservation_releases_room_dates(self):
        first_reservation = self.create_reservation(
            check_in=date(2030, 1, 10),
            check_out=date(2030, 1, 15),
        )

        first_reservation.status = Reservation.Status.CANCELLED
        first_reservation.save()

        second_reservation = self.create_reservation(
            check_in=date(2030, 1, 10),
            check_out=date(2030, 1, 15),
        )

        self.assertEqual(
            first_reservation.status,
            Reservation.Status.CANCELLED,
        )

        self.assertEqual(
            second_reservation.status,
            Reservation.Status.PENDING,
        )

    # ---------------------------------------------------------
    # DATABASE INTEGRITY TESTS
    # ---------------------------------------------------------

    def test_database_rejects_invalid_reservation_status(self):
        reservation = self.create_reservation()

        self.assert_database_rejects(
            lambda: Reservation.objects.filter(
                pk=reservation.pk
            ).update(status="INVALID")
        )

    def test_database_rejects_negative_reservation_prices(self):
        reservation = self.create_reservation()

        self.assert_database_rejects(
            lambda: Reservation.objects.filter(
                pk=reservation.pk
            ).update(price_per_night=Decimal("-1.00"))
        )

        self.assert_database_rejects(
            lambda: Reservation.objects.filter(
                pk=reservation.pk
            ).update(total_amount=Decimal("-1.00"))
        )
