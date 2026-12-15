import datetime
from decimal import Decimal
from unittest import mock
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import FoodCategory, MenuItem, Order, RestaurantTable, TableReservation


class PhotoStorageTests(SimpleTestCase):
    def test_tests_never_use_the_real_bucket(self):
        self.assertFalse(settings.USE_SUPABASE_STORAGE)
        self.assertEqual(
            settings.STORAGES["default"]["BACKEND"],
            "django.core.files.storage.FileSystemStorage",
        )

    def test_upload_command_explains_missing_setup(self):
        with self.assertRaisesMessage(CommandError, "Supabase Storage is not set up"):
            call_command("upload_media")


class ReceiptEmailTests(TestCase):
    """Guests get a receipt as soon as they book or order."""

    def setUp(self):
        suffix = uuid4().hex[:8]
        self.guest = get_user_model().objects.create_user(
            username=f"guest_{suffix}", email=f"guest_{suffix}@example.com",
            password="TemporaryTestPassword123!", first_name="Ram",
        )
        self.client.force_login(self.guest)
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name=f"Deluxe {suffix}", max_occupancy=3)
        self.room = Room.objects.create(
            room_number=f"R-{suffix}", room_type=room_type, price_per_night=Decimal("3000.00")
        )
        category = FoodCategory.objects.create(name=f"Mains {suffix}")
        self.momo = MenuItem.objects.create(category=category, name="Momo", price=Decimal("250.00"))
        RestaurantTable.objects.create(table_number=f"T-{suffix}", capacity=4)

    def test_room_booking_sends_a_receipt(self):
        check_in = self.today + datetime.timedelta(days=5)
        response = self.client.post(reverse("reservations:book", args=[self.room.pk]), {
            "check_in": check_in.isoformat(),
            "check_out": (check_in + datetime.timedelta(days=2)).isoformat(),
            "guests": "2",
        })
        reservation = Reservation.objects.get(customer=self.guest)
        self.assertRedirects(response, reverse("reservations:confirmation", args=[reservation.booking_number]))

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.guest.email])
        self.assertEqual(email.subject, "We've received your room booking - ABC Hotel")
        self.assertIn("Hi Ram", email.body)
        self.assertIn(f"Room {self.room.room_number}", email.body)
        self.assertIn("2 nights", email.body)
        self.assertIn("Total: Rs. 6,000", email.body)
        self.assertIn(reservation.booking_number, email.body)

    def test_table_request_sends_a_receipt(self):
        self.client.post(reverse("restaurant:book_table"), {
            "name": "Sita Sharma", "phone": "9800000000",
            "date": (self.today + datetime.timedelta(days=1)).isoformat(),
            "time": "19:30", "guests": "3",
        })
        booking = TableReservation.objects.get(customer=self.guest)

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.subject, "We've received your table request - ABC Hotel")
        self.assertIn("Hi Sita Sharma", email.body)
        self.assertIn("at 19:30", email.body)
        self.assertIn("3 guests", email.body)
        self.assertIn(booking.booking_number, email.body)

    def test_order_sends_a_receipt_listing_the_dishes(self):
        self.client.post(reverse("restaurant:cart_add"), {"item": self.momo.pk, "quantity": 2})
        response = self.client.post(reverse("restaurant:checkout"), {"fulfillment_type": "TAKEAWAY"})
        order = Order.objects.get(customer=self.guest)
        self.assertRedirects(response, reverse("restaurant:order_detail", args=[order.order_number]))

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.subject, "We've received your order - ABC Hotel")
        self.assertIn("2 x Momo  Rs. 500", email.body)
        self.assertIn("Total: Rs. 500", email.body)
        self.assertIn(
            "http://testserver" + reverse("restaurant:order_detail", args=[order.order_number]),
            email.body,
        )

    def test_mail_failure_does_not_lose_the_order(self):
        self.client.post(reverse("restaurant:cart_add"), {"item": self.momo.pk})
        with mock.patch("apps.core.notifications.send_mail", side_effect=OSError("no server")), \
                self.assertLogs("apps.core.notifications", level="ERROR"):
            response = self.client.post(reverse("restaurant:checkout"), {"fulfillment_type": "TAKEAWAY"})

        order = Order.objects.get(customer=self.guest)
        self.assertRedirects(response, reverse("restaurant:order_detail", args=[order.order_number]))
