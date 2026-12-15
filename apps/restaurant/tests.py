
import datetime
from decimal import Decimal
from unittest import mock
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    DeliveryZone,
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    RestaurantTable,
    TableReservation,
)


class RestaurantModelTests(TestCase):
    """
    Permanent automated tests for restaurant models.

    Covers menu management, restaurant tables, orders,
    order items, delivery, pricing, and payment validation.
    """

    def setUp(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]

        self.user = User.objects.create_user(
            username=f"restaurant_test_{suffix}",
            email=f"restaurant_test_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )

        self.category = FoodCategory.objects.create(
            name="Test Food Category",
            description="Category used for automated tests",
        )

        self.burger = MenuItem.objects.create(
            category=self.category,
            name="Test Burger",
            price=Decimal("350.00"),
        )

        self.coffee = MenuItem.objects.create(
            category=self.category,
            name="Test Coffee",
            price=Decimal("150.00"),
        )

        self.table = RestaurantTable.objects.create(
            table_number=f"T-{suffix}",
            capacity=4,
            status=RestaurantTable.Status.AVAILABLE,
        )

        self.zone = DeliveryZone.objects.create(
            name=f"Test Zone {suffix}",
            delivery_fee=Decimal("80.00"),
            minimum_order_amount=Decimal("500.00"),
            estimated_delivery_minutes=45,
        )

        self.other_zone = DeliveryZone.objects.create(
            name=f"Other Test Zone {suffix}",
            delivery_fee=Decimal("100.00"),
            minimum_order_amount=Decimal("0.00"),
        )

    # ---------------------------------------------------------
    # HELPER METHODS
    # ---------------------------------------------------------

    def create_dine_in_order(self, **kwargs):
        data = {
            "customer": self.user,
            "fulfillment_type": Order.FulfillmentType.DINE_IN,
            "table": self.table,
        }
        data.update(kwargs)

        return Order.objects.create(**data)

    def create_takeaway_order(self, **kwargs):
        data = {
            "customer": self.user,
            "fulfillment_type": Order.FulfillmentType.TAKEAWAY,
        }
        data.update(kwargs)

        return Order.objects.create(**data)

    def create_delivery_order(self, **kwargs):
        data = {
            "customer": self.user,
            "fulfillment_type": Order.FulfillmentType.DELIVERY,
            "delivery_zone": self.zone,
            "recipient_name": "Test Customer",
            "delivery_phone": "9800000000",
            "delivery_address": "Test Delivery Address",
        }
        data.update(kwargs)

        return Order.objects.create(**data)

    def assert_database_rejects(self, operation):
        """
        Verify that a database constraint rejects an operation.
        A savepoint keeps the surrounding test transaction usable.
        """
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                operation()

    # ---------------------------------------------------------
    # CATEGORY AND MENU ITEM TESTS
    # ---------------------------------------------------------

    def test_food_category_creation(self):
        self.assertEqual(
            self.category.name,
            "Test Food Category",
        )
        self.assertTrue(self.category.is_active)

    def test_menu_item_creation(self):
        self.assertEqual(self.burger.price, Decimal("350.00"))
        self.assertEqual(self.burger.category, self.category)
        self.assertTrue(self.burger.is_available)

    def test_duplicate_menu_item_name_in_category_is_rejected(self):
        self.assert_database_rejects(
            lambda: MenuItem.objects.create(
                category=self.category,
                name=self.burger.name,
                price=Decimal("400.00"),
            )
        )

    def test_negative_menu_item_price_is_rejected_by_database(self):
        self.assert_database_rejects(
            lambda: MenuItem.objects.filter(
                pk=self.burger.pk
            ).update(price=Decimal("-1.00"))
        )

    # ---------------------------------------------------------
    # RESTAURANT TABLE TESTS
    # ---------------------------------------------------------

    def test_restaurant_table_creation(self):
        self.assertEqual(self.table.capacity, 4)
        self.assertEqual(
            self.table.status,
            RestaurantTable.Status.AVAILABLE,
        )

    def test_invalid_table_capacity_is_rejected_by_database(self):
        self.assert_database_rejects(
            lambda: RestaurantTable.objects.filter(
                pk=self.table.pk
            ).update(capacity=0)
        )

    def test_invalid_table_status_is_rejected_by_database(self):
        self.assert_database_rejects(
            lambda: RestaurantTable.objects.filter(
                pk=self.table.pk
            ).update(status="BROKEN")
        )

    # ---------------------------------------------------------
    # ORDER FULFILLMENT TESTS
    # ---------------------------------------------------------

    def test_dine_in_order_creation(self):
        order = self.create_dine_in_order()

        self.assertEqual(
            order.fulfillment_type,
            Order.FulfillmentType.DINE_IN,
        )
        self.assertEqual(order.table, self.table)
        self.assertEqual(order.delivery_fee, Decimal("0.00"))
        self.assertEqual(
            order.delivery_status,
            Order.DeliveryStatus.NOT_REQUIRED,
        )

    def test_dine_in_order_requires_table(self):
        with self.assertRaises(ValidationError):
            Order.objects.create(
                customer=self.user,
                fulfillment_type=Order.FulfillmentType.DINE_IN,
            )

    def test_takeaway_order_creation(self):
        order = self.create_takeaway_order()

        self.assertIsNone(order.table)
        self.assertEqual(order.delivery_fee, Decimal("0.00"))
        self.assertEqual(
            order.delivery_status,
            Order.DeliveryStatus.NOT_REQUIRED,
        )

    def test_delivery_order_creation(self):
        order = self.create_delivery_order()

        self.assertEqual(
            order.fulfillment_type,
            Order.FulfillmentType.DELIVERY,
        )
        self.assertEqual(order.delivery_zone, self.zone)
        self.assertEqual(order.delivery_fee, Decimal("80.00"))
        self.assertEqual(
            order.delivery_status,
            Order.DeliveryStatus.PENDING,
        )

    def test_delivery_order_requires_delivery_information(self):
        with self.assertRaises(ValidationError):
            self.create_delivery_order(
                delivery_address="",
            )

    # ---------------------------------------------------------
    # ORDER ITEM AND PRICING TESTS
    # ---------------------------------------------------------

    def test_order_item_captures_menu_name_and_price_snapshot(self):
        order = self.create_takeaway_order()

        item = OrderItem.objects.create(
            order=order,
            menu_item=self.burger,
            quantity=2,
        )

        self.assertEqual(item.item_name, "Test Burger")
        self.assertEqual(item.unit_price, Decimal("350.00"))
        self.assertEqual(item.line_total, Decimal("700.00"))

        self.burger.name = "Updated Burger"
        self.burger.price = Decimal("450.00")
        self.burger.save()

        item.refresh_from_db()

        self.assertEqual(item.item_name, "Test Burger")
        self.assertEqual(item.unit_price, Decimal("350.00"))

    def test_order_total_recalculates_when_items_are_added_and_deleted(self):
        order = self.create_takeaway_order()

        burger_item = OrderItem.objects.create(
            order=order,
            menu_item=self.burger,
            quantity=2,
        )

        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("700.00"))

        coffee_item = OrderItem.objects.create(
            order=order,
            menu_item=self.coffee,
            quantity=1,
        )

        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("850.00"))

        coffee_item.delete()

        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("700.00"))

    def test_delivery_fee_is_included_in_order_total(self):
        order = self.create_delivery_order()

        OrderItem.objects.create(
            order=order,
            menu_item=self.burger,
            quantity=1,
        )

        order.refresh_from_db()

        self.assertEqual(order.delivery_fee, Decimal("80.00"))
        self.assertEqual(order.total_amount, Decimal("430.00"))

    def test_duplicate_menu_item_in_same_order_is_rejected(self):
        order = self.create_takeaway_order()

        OrderItem.objects.create(
            order=order,
            menu_item=self.burger,
            quantity=1,
        )

        self.assert_database_rejects(
            lambda: OrderItem.objects.create(
                order=order,
                menu_item=self.burger,
                quantity=2,
            )
        )

    def test_zero_order_item_quantity_is_rejected_by_database(self):
        order = self.create_takeaway_order()

        self.assert_database_rejects(
            lambda: OrderItem.objects.create(
                order=order,
                menu_item=self.burger,
                quantity=0,
            )
        )

    # ---------------------------------------------------------
    # DELIVERY VALIDATION TESTS
    # ---------------------------------------------------------

    def test_fulfillment_type_cannot_be_changed_after_creation(self):
        order = self.create_dine_in_order()

        order.fulfillment_type = Order.FulfillmentType.TAKEAWAY
        order.table = None

        with self.assertRaises(ValidationError):
            order.save()

    def test_delivery_zone_cannot_be_changed_after_creation(self):
        order = self.create_delivery_order()

        order.delivery_zone = self.other_zone

        with self.assertRaises(ValidationError):
            order.save()

    def test_inactive_zone_cannot_be_used_for_new_delivery_order(self):
        self.zone.is_active = False
        self.zone.save()

        with self.assertRaises(ValidationError):
            self.create_delivery_order()

    def test_existing_order_can_be_updated_after_zone_deactivation(self):
        order = self.create_delivery_order()

        DeliveryZone.objects.filter(
            pk=self.zone.pk
        ).update(is_active=False)

        order.refresh_from_db()

        order.special_instructions = "Updated existing order"
        order.save()

        order.refresh_from_db()

        self.assertEqual(
            order.special_instructions,
            "Updated existing order",
        )

    def test_delivery_fee_snapshot_is_preserved(self):
        order = self.create_delivery_order()

        self.zone.delivery_fee = Decimal("100.00")
        self.zone.save()

        order.special_instructions = "Keep original delivery fee"
        order.save()

        order.refresh_from_db()

        self.assertEqual(order.delivery_fee, Decimal("80.00"))

    def test_exact_delivery_minimum_is_accepted(self):
        order = self.create_delivery_order()

        OrderItem.objects.create(
            order=order,
            menu_item=MenuItem.objects.create(
                category=self.category,
                name="Exact Minimum Test Item",
                price=Decimal("500.00"),
            ),
            quantity=1,
        )

        order.validate_delivery_minimum()

        self.assertEqual(order.total_amount, Decimal("580.00"))

    def test_order_below_delivery_minimum_is_rejected(self):
        order = self.create_delivery_order()

        MenuItem.objects.create(
            category=self.category,
            name="Below Minimum Test Item",
            price=Decimal("499.00"),
        )

        below_minimum_item = MenuItem.objects.get(
            name="Below Minimum Test Item"
        )

        OrderItem.objects.create(
            order=order,
            menu_item=below_minimum_item,
            quantity=1,
        )

        # Rs. 499 food + Rs. 80 delivery = Rs. 579.
        # The delivery fee must not count toward the Rs. 500 minimum.
        order.refresh_from_db()
        self.assertEqual(order.total_amount, Decimal("579.00"))

        with self.assertRaises(ValidationError):
            order.validate_delivery_minimum()

    def test_delivery_zone_cannot_be_deleted_when_used_by_order(self):
        self.create_delivery_order()

        with self.assertRaises(ProtectedError):
            self.zone.delete()

    # ---------------------------------------------------------
    # PAYMENT TESTS
    # ---------------------------------------------------------

    def test_online_payment_method_and_paid_status_are_accepted(self):
        order = self.create_delivery_order(
            payment_method=Order.PaymentMethod.ONLINE,
        )

        self.assertEqual(
            order.payment_method,
            Order.PaymentMethod.ONLINE,
        )

        order.payment_status = Order.PaymentStatus.PAID
        order.save()
        order.refresh_from_db()

        self.assertEqual(
            order.payment_status,
            Order.PaymentStatus.PAID,
        )

    def test_database_rejects_invalid_order_payment_and_delivery_statuses(self):
        order = self.create_delivery_order()

        invalid_values = {
            "status": "INVALID",
            "payment_method": "CRYPTO",
            "payment_status": "PROCESSING",
            "delivery_status": "DRIVING",
        }

        for field, value in invalid_values.items():
            with self.subTest(field=field):
                self.assert_database_rejects(
                    lambda field=field, value=value: (
                        Order.objects.filter(pk=order.pk).update(
                            **{field: value}
                        )
                    )
                )

    # ---------------------------------------------------------
    # DATABASE INTEGRITY TESTS
    # ---------------------------------------------------------

    def test_database_rejects_negative_delivery_fee(self):
        order = self.create_delivery_order()

        self.assert_database_rejects(
            lambda: Order.objects.filter(
                pk=order.pk
            ).update(delivery_fee=Decimal("-1.00"))
        )

    def test_database_rejects_negative_order_total(self):
        order = self.create_takeaway_order()

        self.assert_database_rejects(
            lambda: Order.objects.filter(
                pk=order.pk
            ).update(total_amount=Decimal("-1.00"))
        )

    def test_database_rejects_invalid_fulfillment_combination(self):
        order = self.create_delivery_order()

        # This leaves delivery details attached to a TAKEAWAY order.
        self.assert_database_rejects(
            lambda: Order.objects.filter(
                pk=order.pk
            ).update(
                fulfillment_type=Order.FulfillmentType.TAKEAWAY
            )
        )


class TableReservationViewTests(TestCase):
    """
    Booking a restaurant table from the website.
    """

    def setUp(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]
        self.user = User.objects.create_user(
            username=f"diner_{suffix}",
            email=f"diner_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )
        self.other = User.objects.create_user(
            username=f"other_{suffix}",
            email=f"other_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )
        self.url = reverse("restaurant:book_table")
        self.tomorrow = timezone.localdate() + datetime.timedelta(days=1)

    def form_data(self, **overrides):
        data = {
            "name": "Sita Sharma",
            "phone": "+977 9800000000",
            "date": self.tomorrow.isoformat(),
            "time": "19:30",
            "guests": "2",
            "notes": "Window seat please",
        }
        data.update(overrides)
        return data

    def add_table(self, capacity, status=RestaurantTable.Status.AVAILABLE):
        return RestaurantTable.objects.create(
            table_number=f"T-{uuid4().hex[:8]}",
            capacity=capacity,
            status=status,
        )

    def book_for(self, user, guests, time="19:30"):
        return TableReservation.objects.create(
            customer=user,
            name="Someone",
            phone="9800000000",
            date=self.tomorrow,
            time=datetime.time.fromisoformat(time),
            guests=guests,
        )

    # ── Booking ──

    def test_logged_in_booking_is_saved_and_shown(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, self.form_data())

        reservation = TableReservation.objects.get(customer=self.user)
        self.assertRedirects(
            response,
            reverse("restaurant:table_confirmation", args=[reservation.booking_number]),
        )
        self.assertEqual(reservation.status, TableReservation.Status.PENDING)
        self.assertEqual(reservation.time, datetime.time(19, 30))
        self.assertEqual(reservation.guests, 2)
        self.assertTrue(reservation.booking_number.startswith("TBL-"))

    def test_logged_out_guest_keeps_details_through_login(self):
        response = self.client.post(self.url, self.form_data())

        login = reverse("accounts:login")
        self.assertRedirects(
            response,
            f"{login}?{urlencode({'next': self.url})}",
            fetch_redirect_response=False,
        )
        self.assertFalse(TableReservation.objects.exists())
        self.assertEqual(self.client.session["table_draft"]["name"], "Sita Sharma")

        # After logging in the form is filled in, ready to confirm.
        self.client.force_login(self.user)
        page = self.client.get(self.url)
        self.assertContains(page, 'value="Sita Sharma"')
        self.assertContains(page, "Window seat please")

        self.client.post(self.url, self.form_data())
        self.assertTrue(TableReservation.objects.filter(customer=self.user).exists())
        self.assertNotIn("table_draft", self.client.session)

    def test_past_date_is_rejected(self):
        self.client.force_login(self.user)
        yesterday = timezone.localdate() - datetime.timedelta(days=1)
        response = self.client.post(self.url, self.form_data(date=yesterday.isoformat()))
        self.assertContains(response, "That date has already passed.")
        self.assertFalse(TableReservation.objects.exists())

    def test_date_too_far_ahead_is_rejected(self):
        self.client.force_login(self.user)
        far = timezone.localdate() + datetime.timedelta(days=61)
        response = self.client.post(self.url, self.form_data(date=far.isoformat()))
        self.assertContains(response, "up to 60 days ahead")

    def test_time_that_passed_today_is_rejected(self):
        self.client.force_login(self.user)
        now = timezone.make_aware(
            datetime.datetime.combine(timezone.localdate(), datetime.time(20, 0))
        )
        with mock.patch("django.utils.timezone.now", return_value=now):
            response = self.client.post(
                self.url,
                self.form_data(date=now.date().isoformat(), time="19:30"),
            )
        self.assertContains(response, "That time has already passed today.")

    def test_time_outside_the_slots_is_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(self.url, self.form_data(time="03:00"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TableReservation.objects.exists())

    def test_same_guest_cannot_book_the_same_slot_twice(self):
        self.client.force_login(self.user)
        self.client.post(self.url, self.form_data())
        response = self.client.post(self.url, self.form_data())
        self.assertContains(response, "already have a table booked")
        self.assertEqual(TableReservation.objects.count(), 1)

    # ── Capacity ──

    def test_full_time_slot_is_rejected(self):
        self.add_table(capacity=4)
        self.book_for(self.other, guests=3)

        self.client.force_login(self.user)
        response = self.client.post(self.url, self.form_data(guests="2"))
        self.assertContains(response, "fully booked at that time")
        self.assertFalse(TableReservation.objects.filter(customer=self.user).exists())

    def test_other_time_slots_are_not_affected(self):
        self.add_table(capacity=4)
        self.book_for(self.other, guests=4, time="18:30")

        self.client.force_login(self.user)
        self.client.post(self.url, self.form_data(guests="4"))
        self.assertTrue(TableReservation.objects.filter(customer=self.user).exists())

    def test_cancelled_bookings_free_their_seats(self):
        self.add_table(capacity=4)
        old = self.book_for(self.other, guests=4)
        old.status = TableReservation.Status.CANCELLED
        old.save()

        self.client.force_login(self.user)
        self.client.post(self.url, self.form_data(guests="4"))
        self.assertTrue(TableReservation.objects.filter(customer=self.user).exists())

    def test_tables_under_maintenance_do_not_count(self):
        self.add_table(capacity=2)
        self.add_table(capacity=8, status=RestaurantTable.Status.MAINTENANCE)

        self.client.force_login(self.user)
        response = self.client.post(self.url, self.form_data(guests="4"))
        self.assertContains(response, "fully booked at that time")

    # ── After booking ──

    def test_guest_cannot_see_someone_elses_booking(self):
        reservation = self.book_for(self.other, guests=2)
        self.client.force_login(self.user)
        url = reverse("restaurant:table_confirmation", args=[reservation.booking_number])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_guest_can_cancel_an_upcoming_booking(self):
        reservation = self.book_for(self.user, guests=2)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("restaurant:cancel_table", args=[reservation.booking_number])
        )
        self.assertRedirects(response, reverse("accounts:bookings"))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, TableReservation.Status.CANCELLED)

    def test_guest_cannot_cancel_someone_elses_booking(self):
        reservation = self.book_for(self.other, guests=2)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("restaurant:cancel_table", args=[reservation.booking_number])
        )
        self.assertEqual(response.status_code, 404)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, TableReservation.Status.PENDING)

    def test_my_bookings_lists_table_bookings(self):
        self.book_for(self.user, guests=3)
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:bookings"))
        self.assertContains(response, "Table for 3")
        self.assertContains(response, "Cancel booking")


class FoodOrderingTests(TestCase):
    """
    Ordering food from the website: cart, checkout and orders.
    """

    def setUp(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]
        self.user = User.objects.create_user(
            username=f"eater_{suffix}",
            email=f"eater_{suffix}@example.com",
            password="TemporaryTestPassword123!",
            first_name="Ram",
            last_name="Thapa",
        )
        self.other = User.objects.create_user(
            username=f"someone_{suffix}",
            email=f"someone_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )
        category = FoodCategory.objects.create(name=f"Mains {suffix}")
        self.momo = MenuItem.objects.create(
            category=category, name="Momo", price=Decimal("250.00")
        )
        self.tea = MenuItem.objects.create(
            category=category, name="Masala tea", price=Decimal("80.00")
        )
        self.sold_out = MenuItem.objects.create(
            category=category, name="Sold out", price=Decimal("100.00"), is_available=False
        )
        self.table = RestaurantTable.objects.create(table_number=f"T-{suffix}", capacity=4)
        self.zone = DeliveryZone.objects.create(
            name=f"Lakeside {suffix}",
            delivery_fee=Decimal("100.00"),
            minimum_order_amount=Decimal("500.00"),
        )

    # ── Helpers ──

    def add(self, item, quantity=1):
        return self.client.post(
            reverse("restaurant:cart_add"),
            {"item": item.pk, "quantity": quantity},
        )

    def checkout(self, **data):
        return self.client.post(reverse("restaurant:checkout"), data)

    def delivery_data(self, **overrides):
        data = {
            "fulfillment_type": "DELIVERY",
            "delivery_zone": self.zone.pk,
            "recipient_name": "Ram Thapa",
            "delivery_phone": "9800000000",
            "delivery_address": "Lakeside Road 6",
        }
        data.update(overrides)
        return data

    # ── Cart ──

    def test_adding_dishes_fills_the_cart(self):
        response = self.add(self.momo)
        self.assertRedirects(response, reverse("restaurant:menu"))
        self.add(self.momo, 2)
        self.add(self.tea)
        self.assertEqual(
            self.client.session["cart"],
            {str(self.momo.pk): 3, str(self.tea.pk): 1},
        )

        menu = self.client.get(reverse("restaurant:menu"))
        self.assertContains(menu, "3 in order")
        self.assertContains(menu, "<span data-cart-count>4</span>")  # nav link

    def test_add_from_the_page_script_gets_json(self):
        response = self.client.post(
            reverse("restaurant:cart_add"),
            {"item": self.momo.pk},
            HTTP_ACCEPT="application/json",
        )
        self.client.post(
            reverse("restaurant:cart_add"),
            {"item": self.tea.pk},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "added": True,
            "message": "Added Momo to your order.",
            "in_cart": 1,
            "count": 1,
            "subtotal": "250",
        })
        # No leftover "Added" message on the next page load.
        menu = self.client.get(reverse("restaurant:menu"))
        self.assertNotContains(menu, "to your order.")
        self.assertContains(menu, "<span data-cart-count>2</span>")

    def test_add_without_javascript_still_reloads(self):
        response = self.client.post(
            reverse("restaurant:cart_add"),
            {"item": self.momo.pk, "next": "/menu/#dish-1"},
        )
        self.assertRedirects(response, "/menu/#dish-1", fetch_redirect_response=False)
        menu = self.client.get(reverse("restaurant:menu"))
        self.assertContains(menu, "Added Momo to your order.")

    def test_cart_page_script_gets_json_when_changing_quantity(self):
        self.add(self.momo, 2)
        self.add(self.tea)
        url = reverse("restaurant:cart_update")

        response = self.client.post(url, {"item": self.momo.pk, "quantity": 3}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.json(), {
            "quantity": 3, "line_total": "750", "max_quantity": 20, "count": 4, "subtotal": "830",
        })

        response = self.client.post(url, {"item": self.tea.pk, "quantity": 0}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.json()["quantity"], 0)
        self.assertEqual(response.json()["count"], 3)
        self.assertEqual(self.client.session["cart"], {str(self.momo.pk): 3})

    def test_unavailable_dish_cannot_be_added(self):
        response = self.add(self.sold_out)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("cart", self.client.session)

    def test_quantity_is_capped(self):
        self.add(self.momo, 50)
        self.assertEqual(self.client.session["cart"], {str(self.momo.pk): 20})

    def test_quantity_can_be_changed_and_removed(self):
        self.add(self.momo, 2)
        url = reverse("restaurant:cart_update")
        self.client.post(url, {"item": self.momo.pk, "quantity": 5})
        self.assertEqual(self.client.session["cart"], {str(self.momo.pk): 5})
        self.client.post(url, {"item": self.momo.pk, "quantity": 0})
        self.assertEqual(self.client.session["cart"], {})

    def test_dish_taken_off_the_menu_drops_out_of_the_cart(self):
        self.add(self.momo)
        self.add(self.tea)
        self.tea.is_available = False
        self.tea.save()

        response = self.client.get(reverse("restaurant:cart"))
        self.assertContains(response, "no longer available")
        self.assertContains(response, "<h2>Momo</h2>")
        self.assertNotContains(response, "<h2>Masala tea</h2>")
        self.assertEqual(self.client.session["cart"], {str(self.momo.pk): 1})

    # ── Checkout ──

    def test_checkout_needs_login_and_keeps_the_cart(self):
        self.add(self.momo)
        response = self.client.get(reverse("restaurant:checkout"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

        self.client.force_login(self.user)
        response = self.client.get(reverse("restaurant:checkout"))
        self.assertContains(response, "Momo")

    def test_empty_cart_cannot_check_out(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("restaurant:checkout"))
        self.assertRedirects(response, reverse("restaurant:menu"))

    def test_takeaway_order_is_placed(self):
        self.client.force_login(self.user)
        self.add(self.momo, 2)
        self.add(self.tea)

        response = self.checkout(fulfillment_type="TAKEAWAY", special_instructions="Extra chutney")

        order = Order.objects.get(customer=self.user)
        self.assertRedirects(
            response, reverse("restaurant:order_detail", args=[order.order_number])
        )
        self.assertEqual(order.fulfillment_type, Order.FulfillmentType.TAKEAWAY)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(order.payment_method, Order.PaymentMethod.CASH_ON_DELIVERY)
        self.assertEqual(order.total_amount, Decimal("580.00"))
        self.assertEqual(order.special_instructions, "Extra chutney")
        self.assertEqual(
            sorted((i.item_name, i.quantity) for i in order.items.all()),
            [("Masala tea", 1), ("Momo", 2)],
        )
        self.assertNotIn("cart", self.client.session)

    def test_takeaway_ignores_delivery_details(self):
        self.client.force_login(self.user)
        self.add(self.momo)
        self.checkout(**self.delivery_data(fulfillment_type="TAKEAWAY"))
        order = Order.objects.get(customer=self.user)
        self.assertIsNone(order.delivery_zone)
        self.assertEqual(order.delivery_address, "")
        self.assertEqual(order.delivery_fee, Decimal("0.00"))

    def test_dine_in_needs_a_table(self):
        self.client.force_login(self.user)
        self.add(self.momo)

        response = self.checkout(fulfillment_type="DINE_IN")
        self.assertContains(response, "Please pick the table")
        self.assertFalse(Order.objects.exists())

        self.checkout(fulfillment_type="DINE_IN", table=self.table.pk)
        self.assertEqual(Order.objects.get(customer=self.user).table, self.table)

    def test_delivery_adds_the_zone_fee(self):
        self.client.force_login(self.user)
        self.add(self.momo, 2)  # Rs. 500, exactly the minimum

        self.checkout(**self.delivery_data())

        order = Order.objects.get(customer=self.user)
        self.assertEqual(order.delivery_fee, Decimal("100.00"))
        self.assertEqual(order.total_amount, Decimal("600.00"))
        self.assertEqual(order.delivery_status, Order.DeliveryStatus.PENDING)

    def test_delivery_needs_an_address(self):
        self.client.force_login(self.user)
        self.add(self.momo, 2)
        response = self.checkout(**self.delivery_data(delivery_address=""))
        self.assertContains(response, "Please enter the delivery address.")
        self.assertFalse(Order.objects.exists())

    def test_delivery_below_the_minimum_is_rejected_and_nothing_is_saved(self):
        self.client.force_login(self.user)
        self.add(self.momo)  # Rs. 250, under the Rs. 500 minimum

        response = self.checkout(**self.delivery_data())

        self.assertContains(response, "Minimum delivery order is Rs. 500")
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderItem.objects.exists())
        self.assertIn("cart", self.client.session)  # still there to fix

    def test_inactive_zone_is_not_offered(self):
        self.zone.is_active = False
        self.zone.save()
        self.client.force_login(self.user)
        self.add(self.momo, 2)
        response = self.client.get(reverse("restaurant:checkout"))
        self.assertNotContains(response, 'value="DELIVERY"')

    # ── After ordering ──

    def place_takeaway(self, user):
        order = Order.objects.create(customer=user, fulfillment_type=Order.FulfillmentType.TAKEAWAY)
        OrderItem.objects.create(order=order, menu_item=self.momo, quantity=1)
        return order

    def test_guest_cannot_see_someone_elses_order(self):
        order = self.place_takeaway(self.other)
        self.client.force_login(self.user)
        response = self.client.get(reverse("restaurant:order_detail", args=[order.order_number]))
        self.assertEqual(response.status_code, 404)

    def test_pending_order_can_be_cancelled(self):
        order = self.place_takeaway(self.user)
        self.client.force_login(self.user)
        self.client.post(reverse("restaurant:cancel_order", args=[order.order_number]))
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)

    def test_order_being_prepared_cannot_be_cancelled(self):
        order = self.place_takeaway(self.user)
        order.status = Order.Status.PREPARING
        order.save()
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("restaurant:cancel_order", args=[order.order_number]), follow=True
        )
        self.assertContains(response, "already started on this order")
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PREPARING)

    def test_my_bookings_lists_orders(self):
        self.place_takeaway(self.user)
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:bookings"))
        self.assertContains(response, "Food orders")
        self.assertContains(response, "Cancel order")
