import datetime
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import CustomUser
from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import (
    DeliveryZone,
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    TableReservation,
)

Role = CustomUser.Role


class DashboardTestCase(TestCase):
    def setUp(self):
        self.suffix = uuid4().hex[:8]
        self.today = timezone.localdate()
        self.guest = self.make_user("guest", Role.CUSTOMER)
        self.cook = self.make_user("cook", Role.RESTAURANT_STAFF)
        self.desk = self.make_user("desk", Role.HOTEL_STAFF)
        self.boss = self.make_user("boss", Role.ADMIN)

    def make_user(self, name, role):
        return get_user_model().objects.create_user(
            username=f"{name}_{self.suffix}",
            email=f"{name}_{self.suffix}@example.com",
            password="TemporaryTestPassword123!",
            role=role,
        )

    def post_status(self, url, to, seen):
        return self.client.post(url, {"to": to, "from": seen})


class AccessTests(DashboardTestCase):
    def test_logged_out_visitor_is_sent_to_login(self):
        response = self.client.get(reverse("dashboard:restaurant"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_guests_are_refused(self):
        self.client.force_login(self.guest)
        for name in ("index", "restaurant", "hotel"):
            self.assertEqual(self.client.get(reverse(f"dashboard:{name}")).status_code, 403)

    def test_each_staff_role_sees_only_its_board(self):
        self.client.force_login(self.cook)
        self.assertRedirects(self.client.get(reverse("dashboard:index")), reverse("dashboard:restaurant"))
        self.assertEqual(self.client.get(reverse("dashboard:hotel")).status_code, 403)

        self.client.force_login(self.desk)
        self.assertRedirects(self.client.get(reverse("dashboard:index")), reverse("dashboard:hotel"))
        self.assertEqual(self.client.get(reverse("dashboard:restaurant")).status_code, 403)

    def test_admin_sees_both_boards(self):
        self.client.force_login(self.boss)
        self.assertEqual(self.client.get(reverse("dashboard:restaurant")).status_code, 200)
        response = self.client.get(reverse("dashboard:hotel"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("dashboard:restaurant"))  # tab

    def test_staff_link_shows_only_for_staff(self):
        self.client.force_login(self.guest)
        self.assertNotContains(self.client.get(reverse("core:home")), reverse("dashboard:index"))
        self.client.force_login(self.cook)
        self.assertContains(self.client.get(reverse("core:home")), reverse("dashboard:index"))

    def test_staff_cannot_change_the_other_area(self):
        self.client.force_login(self.desk)
        url = reverse("dashboard:order_status", args=["ORD-NOPE"])
        self.assertEqual(self.client.post(url, {"to": "PREPARING"}).status_code, 403)


class RestaurantBoardTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        category = FoodCategory.objects.create(name=f"Mains {self.suffix}")
        self.momo = MenuItem.objects.create(category=category, name="Momo", price=Decimal("250.00"))
        self.zone = DeliveryZone.objects.create(name=f"Zone {self.suffix}", delivery_fee=Decimal("100.00"))
        self.client.force_login(self.cook)

    def order(self, **kwargs):
        data = {"customer": self.guest, "fulfillment_type": Order.FulfillmentType.TAKEAWAY}
        data.update(kwargs)
        order = Order.objects.create(**data)
        OrderItem.objects.create(order=order, menu_item=self.momo, quantity=2)
        return order

    def url(self, order):
        return reverse("dashboard:order_status", args=[order.order_number])

    def test_board_shows_active_orders_in_columns(self):
        self.order(special_instructions="No onions")
        done = self.order()
        done.status = Order.Status.COMPLETED
        done.save()

        response = self.client.get(reverse("dashboard:restaurant"))
        self.assertContains(response, "2×</b> Momo", count=1)
        self.assertContains(response, "No onions")
        self.assertContains(response, "Start preparing")
        self.assertContains(response, "1 completed")

    def test_order_moves_through_the_kitchen(self):
        order = self.order()
        for seen, to in (("PENDING", "PREPARING"), ("PREPARING", "READY"), ("READY", "COMPLETED")):
            response = self.post_status(self.url(order), to, seen)
            self.assertRedirects(response, reverse("dashboard:restaurant"))
            order.refresh_from_db()
            self.assertEqual(order.status, to)
        self.assertEqual(order.payment_status, Order.PaymentStatus.PAID)

    def test_completed_delivery_is_marked_delivered(self):
        order = self.order(
            fulfillment_type=Order.FulfillmentType.DELIVERY,
            delivery_zone=self.zone,
            recipient_name="Ram",
            delivery_phone="9800000000",
            delivery_address="Lakeside 6",
        )
        order.status = Order.Status.READY
        order.save()
        self.post_status(self.url(order), "COMPLETED", "READY")
        order.refresh_from_db()
        self.assertEqual(order.delivery_status, Order.DeliveryStatus.DELIVERED)

    def test_steps_cannot_be_skipped(self):
        order = self.order()
        response = self.post_status(self.url(order), "COMPLETED", "PENDING")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertContains(self.client.get(response["Location"]), "can&#x27;t be changed that way")

    def test_stale_page_does_not_overwrite(self):
        order = self.order()
        order.status = Order.Status.CANCELLED  # e.g. the guest cancelled
        order.save()
        response = self.post_status(self.url(order), "PREPARING", "PENDING")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertContains(self.client.get(response["Location"]), "already updated to Cancelled")

    def test_table_bookings_for_the_picked_day(self):
        tomorrow = self.today + datetime.timedelta(days=1)
        booking = TableReservation.objects.create(
            customer=self.guest, name="Sita", phone="9800000000",
            date=tomorrow, time=datetime.time(19, 30), guests=4,
        )
        today_page = self.client.get(reverse("dashboard:restaurant"))
        self.assertNotContains(today_page, "Sita")

        page = self.client.get(reverse("dashboard:restaurant"), {"date": tomorrow.isoformat()})
        self.assertContains(page, "Sita")
        self.assertContains(page, "4 seats booked")

        url = reverse("dashboard:table_status", args=[booking.booking_number])
        self.post_status(url, "CONFIRMED", "PENDING")
        self.post_status(url, "SEATED", "CONFIRMED")
        booking.refresh_from_db()
        self.assertEqual(booking.status, TableReservation.Status.SEATED)


class HotelBoardTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        room_type = RoomType.objects.create(name=f"Deluxe {self.suffix}", max_occupancy=3)
        self.room = Room.objects.create(
            room_number=f"D-{self.suffix}", room_type=room_type, price_per_night=Decimal("3000.00")
        )
        self.client.force_login(self.desk)

    def stay(self, start, nights=2, status=Reservation.Status.CONFIRMED):
        reservation = Reservation.objects.create(
            customer=self.guest, room=self.room, guests=2,
            check_in=self.today + datetime.timedelta(days=start),
            check_out=self.today + datetime.timedelta(days=start + nights),
        )
        if status != Reservation.Status.PENDING:
            reservation.status = status
            reservation.save()
        return reservation

    def url(self, reservation):
        return reverse("dashboard:reservation_status", args=[reservation.booking_number])

    def test_board_sorts_bookings_into_sections(self):
        self.stay(0)
        response = self.client.get(reverse("dashboard:hotel"))
        self.assertContains(response, "1 arriving")
        self.assertContains(response, "Check in")
        self.assertContains(response, self.room.room_number)

    def test_check_in_and_out_update_the_room(self):
        reservation = self.stay(0)

        self.post_status(self.url(reservation), "CHECKED_IN", "CONFIRMED")
        reservation.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_IN)
        self.assertEqual(self.room.status, Room.Status.OCCUPIED)

        self.post_status(self.url(reservation), "CHECKED_OUT", "CHECKED_IN")
        reservation.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CHECKED_OUT)
        self.assertEqual(self.room.status, Room.Status.AVAILABLE)

    def test_cannot_check_in_before_arrival_date(self):
        reservation = self.stay(3)
        response = self.post_status(self.url(reservation), "CHECKED_IN", "CONFIRMED")
        reservation.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CONFIRMED)
        self.assertEqual(self.room.status, Room.Status.AVAILABLE)
        self.assertContains(self.client.get(response["Location"]), "before their arrival date")

    def test_pending_request_can_be_confirmed_or_rejected(self):
        first = self.stay(5, status=Reservation.Status.PENDING)
        page = self.client.get(reverse("dashboard:hotel"))
        self.assertContains(page, "1 request to answer")

        self.post_status(self.url(first), "REJECTED", "PENDING")
        first.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.REJECTED)

        second = self.stay(5, status=Reservation.Status.PENDING)
        self.post_status(self.url(second), "CONFIRMED", "PENDING")
        second.refresh_from_db()
        self.assertEqual(second.status, Reservation.Status.CONFIRMED)
