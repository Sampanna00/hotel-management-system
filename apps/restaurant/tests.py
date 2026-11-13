
from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from .models import (
    DeliveryZone,
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    RestaurantTable,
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
