
from decimal import Decimal
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from .models import Room, RoomType


class HotelModelTests(TestCase):
    """
    Automated tests for hotel room types and rooms.
    """

    def setUp(self):
        suffix = uuid4().hex[:8]

        self.room_type = RoomType.objects.create(
            name=f"Deluxe Test {suffix}",
            description="Room type for automated testing",
            max_occupancy=3,
            amenities="Wi-Fi, TV, Air Conditioning",
        )

        self.room = Room.objects.create(
            room_number=f"HT-{suffix}",
            room_type=self.room_type,
            description="Test hotel room",
            price_per_night=Decimal("3500.00"),
            floor="First",
            status=Room.Status.AVAILABLE,
        )

    def assert_database_rejects(self, operation):
        """
        Verify that a database constraint rejects an operation.
        """
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                operation()

    # ---------------------------------------------------------
    # ROOM TYPE TESTS
    # ---------------------------------------------------------

    def test_room_type_creation(self):
        self.assertEqual(
            self.room_type.max_occupancy,
            3,
        )
        self.assertTrue(self.room_type.is_active)

    def test_default_room_type_occupancy(self):
        room_type = RoomType.objects.create(
            name=f"Standard Test {uuid4().hex[:8]}",
        )

        self.assertEqual(room_type.max_occupancy, 2)

    def test_database_rejects_zero_room_type_occupancy(self):
        self.assert_database_rejects(
            lambda: RoomType.objects.filter(
                pk=self.room_type.pk
            ).update(max_occupancy=0)
        )

    # ---------------------------------------------------------
    # ROOM TESTS
    # ---------------------------------------------------------

    def test_room_creation(self):
        self.assertEqual(
            self.room.price_per_night,
            Decimal("3500.00"),
        )
        self.assertEqual(self.room.room_type, self.room_type)
        self.assertEqual(
            self.room.status,
            Room.Status.AVAILABLE,
        )

    def test_duplicate_room_number_is_rejected(self):
        self.assert_database_rejects(
            lambda: Room.objects.create(
                room_number=self.room.room_number,
                room_type=self.room_type,
                price_per_night=Decimal("4000.00"),
            )
        )

    def test_database_rejects_negative_room_price(self):
        self.assert_database_rejects(
            lambda: Room.objects.filter(
                pk=self.room.pk
            ).update(
                price_per_night=Decimal("-1.00")
            )
        )

    def test_database_rejects_invalid_room_status(self):
        self.assert_database_rejects(
            lambda: Room.objects.filter(
                pk=self.room.pk
            ).update(status="BROKEN")
        )

    # ---------------------------------------------------------
    # RELATIONSHIP AND DELETION TESTS
    # ---------------------------------------------------------

    def test_room_type_cannot_be_deleted_while_rooms_exist(self):
        with self.assertRaises(ProtectedError):
            self.room_type.delete()
