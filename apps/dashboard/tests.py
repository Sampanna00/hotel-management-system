import datetime
from decimal import Decimal
from unittest import mock
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core import mail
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
        self.assertEqual(self.client.get(reverse("dashboard:tables")).status_code, 403)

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
        # Table bookings are not on the food orders page.
        orders_page = self.client.get(reverse("dashboard:restaurant"), {"date": tomorrow.isoformat()})
        self.assertNotContains(orders_page, "Sita")

        url = reverse("dashboard:table_status", args=[booking.booking_number])
        response = self.post_status(url, "CONFIRMED", "PENDING")
        self.assertRedirects(response, reverse("dashboard:tables"))

        # Once answered, it's listed only under its own day.
        today_page = self.client.get(reverse("dashboard:tables"))
        self.assertNotContains(today_page, "Sita")
        page = self.client.get(reverse("dashboard:tables"), {"date": tomorrow.isoformat()})
        self.assertContains(page, "Sita")
        self.assertContains(page, "4 seats booked")

        self.post_status(url, "SEATED", "CONFIRMED")
        booking.refresh_from_db()
        self.assertEqual(booking.status, TableReservation.Status.SEATED)


class TableOverviewTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.cook)

    def book(self, days_ahead, name, guests=2, status=None):
        booking = TableReservation.objects.create(
            customer=self.guest, name=name, phone="9800000000",
            date=self.today + datetime.timedelta(days=days_ahead),
            time=datetime.time(19, 30), guests=guests,
        )
        if status:
            booking.status = status
            booking.save()
        return booking

    def test_future_request_shows_on_todays_page(self):
        booking = self.book(3, "Future Guest", guests=5)
        page = self.client.get(reverse("dashboard:tables"))

        # In "Waiting for a reply", with buttons, without picking the day.
        self.assertContains(page, "Future Guest")
        self.assertContains(page, reverse("dashboard:table_status", args=[booking.booking_number]))
        # And the 14-day strip flags that day.
        self.assertContains(page, "1 waiting")
        self.assertContains(page, "1 booking · 5 seats")

    def test_answered_and_past_bookings_are_not_waiting(self):
        self.book(2, "Already Confirmed", status=TableReservation.Status.CONFIRMED)
        self.book(-1, "Yesterday Pending")
        page = self.client.get(reverse("dashboard:tables"))
        self.assertNotContains(page, "Yesterday Pending")
        self.assertNotContains(page, "Already Confirmed")  # only listed on its own day
        self.assertContains(page, "No bookings waiting")

    def test_go_to_any_date(self):
        far = self.today + datetime.timedelta(days=40)
        self.book(40, "Far Away", status=TableReservation.Status.CONFIRMED)
        page = self.client.get(reverse("dashboard:tables"), {"date": far.isoformat()})
        self.assertContains(page, "Far Away")


class TabCountTests(DashboardTestCase):
    def test_tabs_show_what_is_waiting(self):
        category = FoodCategory.objects.create(name=f"Tabs {self.suffix}")
        momo = MenuItem.objects.create(category=category, name="Momo", price=Decimal("250.00"))
        for _ in range(2):
            order = Order.objects.create(customer=self.guest, fulfillment_type=Order.FulfillmentType.TAKEAWAY)
            OrderItem.objects.create(order=order, menu_item=momo, quantity=1)
        started = Order.objects.create(customer=self.guest, fulfillment_type=Order.FulfillmentType.TAKEAWAY)
        started.status = Order.Status.PREPARING
        started.save()

        TableReservation.objects.create(
            customer=self.guest, name="Sita", phone="9800000000",
            date=self.today + datetime.timedelta(days=2), time=datetime.time(19, 30), guests=2,
        )
        TableReservation.objects.create(  # in the past: not counted
            customer=self.guest, name="Old", phone="9800000000",
            date=self.today - datetime.timedelta(days=1), time=datetime.time(19, 30), guests=2,
        )

        room_type = RoomType.objects.create(name=f"Tabs {self.suffix}", max_occupancy=2)
        room = Room.objects.create(room_number=f"TB-{self.suffix}", room_type=room_type, price_per_night=Decimal("1000"))
        Reservation.objects.create(
            customer=self.guest, room=room, guests=1,
            check_in=self.today + datetime.timedelta(days=4),
            check_out=self.today + datetime.timedelta(days=5),
        )

        self.client.force_login(self.boss)
        page = self.client.get(reverse("dashboard:restaurant")).content.decode()
        self.assertIn('title="New orders">2<', page)
        self.assertIn('title="Waiting for a reply">1<', page)
        self.assertIn('title="Room bookings waiting for a reply">1<', page)

    def test_no_badge_when_nothing_is_waiting(self):
        self.client.force_login(self.cook)
        self.assertNotContains(self.client.get(reverse("dashboard:restaurant")), "dash__badge")

    def test_counts_are_not_worked_out_on_public_pages(self):
        self.client.force_login(self.boss)
        response = self.client.get(reverse("core:home"))
        self.assertNotIn("tab_counts", response.context)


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


class StaffStatusTests(DashboardTestCase):
    def test_staff_roles_get_staff_status_and_customers_lose_it(self):
        self.assertTrue(self.cook.is_staff)
        self.assertTrue(self.desk.is_staff)
        self.assertTrue(self.boss.is_staff)
        self.assertFalse(self.guest.is_staff)

        self.cook.role = Role.CUSTOMER
        self.cook.save()
        self.assertFalse(self.cook.is_staff)

    def test_staff_can_open_admin_but_not_manage_users(self):
        self.client.force_login(self.cook)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertEqual(
            self.client.get(reverse("admin:accounts_customuser_changelist")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("admin:restaurant_menuitem_changelist")).status_code, 200
        )

    def test_admin_site_link_shows_for_admins_only(self):
        self.client.force_login(self.desk)
        self.assertNotContains(self.client.get(reverse("dashboard:hotel")), reverse("admin:index"))
        self.client.force_login(self.cook)
        self.assertNotContains(self.client.get(reverse("dashboard:restaurant")), reverse("admin:index"))
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("dashboard:hotel")), reverse("admin:index"))


class MenuManagementTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.category = FoodCategory.objects.create(name=f"Snacks {self.suffix}")
        self.momo = MenuItem.objects.create(
            category=self.category, name="Momo", price=Decimal("250.00")
        )
        self.client.force_login(self.cook)

    def test_menu_page_lists_dishes_by_category(self):
        response = self.client.get(reverse("dashboard:menu"))
        self.assertContains(response, self.category.name)
        self.assertContains(response, "Momo")
        self.assertContains(response, "Mark sold out")

    def test_add_a_dish(self):
        response = self.client.post(reverse("dashboard:menu_item_add"), {
            "category": self.category.pk,
            "name": "Sel roti",
            "description": "Sweet rice bread",
            "price": "120",
            "is_available": "on",
        })
        self.assertRedirects(response, reverse("dashboard:menu"))
        dish = MenuItem.objects.get(name="Sel roti")
        self.assertEqual(dish.price, Decimal("120.00"))
        self.assertTrue(dish.is_available)

    def test_add_dish_shows_errors(self):
        response = self.client.post(reverse("dashboard:menu_item_add"), {
            "category": self.category.pk, "name": "", "price": "-5",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(MenuItem.objects.filter(price__lt=0).exists())

    def test_edit_a_dish(self):
        url = reverse("dashboard:menu_item_edit", args=[self.momo.pk])
        self.assertContains(self.client.get(url), 'value="Momo"')
        self.client.post(url, {
            "category": self.category.pk, "name": "Steamed momo", "price": "300",
        })
        self.momo.refresh_from_db()
        self.assertEqual(self.momo.name, "Steamed momo")
        self.assertEqual(self.momo.price, Decimal("300.00"))
        self.assertFalse(self.momo.is_available)  # box left unticked

    def test_sold_out_switch(self):
        url = reverse("dashboard:menu_item_toggle", args=[self.momo.pk])
        self.client.post(url)
        self.momo.refresh_from_db()
        self.assertFalse(self.momo.is_available)
        self.client.post(url)
        self.momo.refresh_from_db()
        self.assertTrue(self.momo.is_available)

    def test_add_a_category(self):
        self.client.post(reverse("dashboard:category_add"), {"name": "Drinks", "is_active": "on"})
        self.assertTrue(FoodCategory.objects.filter(name="Drinks", is_active=True).exists())

    def test_hotel_staff_cannot_manage_the_menu(self):
        self.client.force_login(self.desk)
        self.assertEqual(self.client.get(reverse("dashboard:menu")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:menu_item_add")).status_code, 403)
        self.assertEqual(
            self.client.post(reverse("dashboard:menu_item_toggle", args=[self.momo.pk])).status_code, 403
        )

    def test_logged_out_visitor_is_sent_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("dashboard:menu_item_add"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])


class RoomManagementTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.room_type = RoomType.objects.create(name=f"Suite {self.suffix}", max_occupancy=2)
        self.room = Room.objects.create(
            room_number=f"S-{self.suffix}", room_type=self.room_type, price_per_night=Decimal("5000.00")
        )
        self.client.force_login(self.desk)

    def room_data(self, **overrides):
        data = {
            "room_number": self.room.room_number,
            "room_type": self.room_type.pk,
            "floor": "First",
            "price_per_night": "5500",
            "status": "AVAILABLE",
        }
        data.update(overrides)
        return data

    def test_rooms_page_lists_rooms_and_types(self):
        response = self.client.get(reverse("dashboard:rooms"))
        self.assertContains(response, self.room.room_number)
        self.assertContains(response, self.room_type.name)

    def test_add_a_room_type_and_a_room(self):
        self.client.post(reverse("dashboard:room_type_add"), {
            "name": "Family", "max_occupancy": "4", "is_active": "on",
        })
        family = RoomType.objects.get(name="Family")

        response = self.client.post(reverse("dashboard:room_add"), self.room_data(
            room_number=f"F-{self.suffix}", room_type=family.pk,
        ))
        self.assertRedirects(response, reverse("dashboard:rooms"))
        self.assertTrue(Room.objects.filter(room_number=f"F-{self.suffix}", room_type=family).exists())

    def test_edit_a_room(self):
        self.client.post(reverse("dashboard:room_edit", args=[self.room.pk]), self.room_data())
        self.room.refresh_from_db()
        self.assertEqual(self.room.price_per_night, Decimal("5500.00"))
        self.assertEqual(self.room.floor, "First")

    def test_room_with_a_guest_cannot_go_into_maintenance(self):
        reservation = Reservation.objects.create(
            customer=self.guest, room=self.room, guests=1,
            check_in=self.today, check_out=self.today + datetime.timedelta(days=1),
        )
        reservation.status = Reservation.Status.CHECKED_IN
        reservation.save()

        response = self.client.post(
            reverse("dashboard:room_edit", args=[self.room.pk]),
            self.room_data(status="MAINTENANCE"),
        )
        self.assertContains(response, "Check them out first.")
        self.room.refresh_from_db()
        self.assertNotEqual(self.room.status, Room.Status.MAINTENANCE)

    def test_restaurant_staff_cannot_manage_rooms(self):
        self.client.force_login(self.cook)
        self.assertEqual(self.client.get(reverse("dashboard:rooms")).status_code, 403)
        self.assertEqual(self.client.get(reverse("dashboard:room_add")).status_code, 403)


class GuestEmailTests(DashboardTestCase):
    """Guests hear about the changes that matter to them, and only those."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)
        category = FoodCategory.objects.create(name=f"Mains {self.suffix}")
        self.momo = MenuItem.objects.create(category=category, name="Momo", price=Decimal("250.00"))
        room_type = RoomType.objects.create(name=f"Deluxe {self.suffix}", max_occupancy=3)
        self.room = Room.objects.create(
            room_number=f"E-{self.suffix}", room_type=room_type, price_per_night=Decimal("3000.00")
        )

    def table(self):
        return TableReservation.objects.create(
            customer=self.guest, name="Sita", phone="9800000000",
            date=self.today + datetime.timedelta(days=3), time=datetime.time(19, 30), guests=4,
        )

    def change_table(self, booking, to, seen):
        return self.post_status(reverse("dashboard:table_status", args=[booking.booking_number]), to, seen)

    def test_confirming_a_table_emails_the_guest(self):
        booking = self.table()
        response = self.change_table(booking, "CONFIRMED", "PENDING")

        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, [self.guest.email])
        self.assertIn("Your table is booked", email.subject)
        self.assertIn("Hi Sita", email.body)
        self.assertIn("4 guests", email.body)
        self.assertIn("19:30", email.body)
        self.assertIn(booking.booking_number, email.body)
        self.assertIn("http://testserver" + reverse("accounts:bookings"), email.body)
        self.assertContains(self.client.get(response["Location"]), "The guest has been emailed.")

    def test_declining_and_cancelling_a_table_read_differently(self):
        declined = self.table()
        self.change_table(declined, "CANCELLED", "PENDING")
        cancelled = self.table()
        self.change_table(cancelled, "CONFIRMED", "PENDING")
        self.change_table(cancelled, "CANCELLED", "CONFIRMED")

        subjects = [m.subject for m in mail.outbox]
        self.assertIn("We couldn't book your table - ABC Hotel", subjects)
        self.assertIn("Your table booking was cancelled - ABC Hotel", subjects)

    def test_changes_made_in_person_send_nothing(self):
        booking = self.table()
        self.change_table(booking, "CONFIRMED", "PENDING")
        mail.outbox.clear()
        self.change_table(booking, "SEATED", "CONFIRMED")
        self.change_table(booking, "COMPLETED", "SEATED")
        self.assertEqual(mail.outbox, [])

    def test_refused_change_sends_nothing(self):
        booking = self.table()
        self.change_table(booking, "SEATED", "PENDING")  # not an allowed step
        self.assertEqual(mail.outbox, [])

    def test_order_updates_follow_the_kitchen(self):
        order = Order.objects.create(customer=self.guest, fulfillment_type=Order.FulfillmentType.TAKEAWAY)
        OrderItem.objects.create(order=order, menu_item=self.momo, quantity=1)
        url = reverse("dashboard:order_status", args=[order.order_number])
        for seen, to in (("PENDING", "PREPARING"), ("PREPARING", "READY"), ("READY", "COMPLETED")):
            self.post_status(url, to, seen)

        self.assertEqual(
            [m.subject for m in mail.outbox],
            ["We're preparing your order - ABC Hotel", "Your order is ready - ABC Hotel"],
        )
        self.assertIn("ready to collect", mail.outbox[1].body)
        self.assertIn(reverse("restaurant:order_detail", args=[order.order_number]), mail.outbox[1].body)

    def test_room_confirmation_and_rejection(self):
        def stay(days):
            return Reservation.objects.create(
                customer=self.guest, room=self.room, guests=2,
                check_in=self.today + datetime.timedelta(days=days),
                check_out=self.today + datetime.timedelta(days=days + 2),
            )

        yes, no = stay(10), stay(20)
        self.post_status(reverse("dashboard:reservation_status", args=[yes.booking_number]), "CONFIRMED", "PENDING")
        self.post_status(reverse("dashboard:reservation_status", args=[no.booking_number]), "REJECTED", "PENDING")

        self.assertEqual(
            [m.subject for m in mail.outbox],
            ["Your room booking is confirmed - ABC Hotel", "We couldn't accept your room booking - ABC Hotel"],
        )
        self.assertIn(f"Room {self.room.room_number}", mail.outbox[0].body)

    def test_mail_failure_keeps_the_change(self):
        booking = self.table()
        with mock.patch("apps.dashboard.notifications.send_mail", side_effect=OSError("no server")), \
                self.assertLogs("apps.dashboard.notifications", level="ERROR"):
            response = self.change_table(booking, "CONFIRMED", "PENDING")

        booking.refresh_from_db()
        self.assertEqual(booking.status, TableReservation.Status.CONFIRMED)
        page = self.client.get(response["Location"])
        self.assertContains(page, "Pending → Confirmed.")
        self.assertNotContains(page, "The guest has been emailed.")
