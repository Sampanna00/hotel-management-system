"""Reset the database to a believable demo hotel.

    python manage.py seed_demo            # show what would be deleted
    python manage.py seed_demo --yes      # do it

Deletes every booking, order and table booking, and any room, room type,
dish, category, table or delivery zone that isn't part of the demo, then
fills in the demo set. Bookings and orders are dated around today, so it is
re-run nightly to put the demo back.

Accounts: the demo logins and sample guests are recreated. Real people who
signed up keep their accounts (only their bookings and orders go), unless
they haven't logged in for --keep-days days (default 30). Admin and staff
accounts are always kept.

Photos already on rooms and dishes are reused: new rooms take the photo of
a room of the same type, and dishes keep theirs by name.

The demo logins' password comes from --password or DEMO_PASSWORD.
"""

import datetime
import os
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.demo import DEMO_DOMAIN

from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import (
    DeliveryZone,
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    RestaurantTable,
    TableReservation,
)

User = get_user_model()
Role = User.Role

# ── The demo hotel ──

ROOM_TYPES = {
    "Standard": (2, "A calm, comfortable room for two with everything you need for a good night's sleep.",
                 "Wi-Fi, Air conditioning, TV, Hot shower, Tea and coffee"),
    "Deluxe": (2, "More space, a king bed and a sitting area, with views over the garden.",
               "Wi-Fi, Air conditioning, Smart TV, Mini bar, Bathtub, Work desk"),
    "Family Suite": (4, "Two connected rooms for families: a king bed, two singles and a shared lounge.",
                     "Wi-Fi, Air conditioning, Smart TV, Mini bar, Lounge, Two bathrooms"),
    "Premium Suite": (4, "Our largest suite, with a private balcony facing the lake and mountains.",
                      "Wi-Fi, Air conditioning, Smart TV, Mini bar, Balcony, Bathtub, Lake view"),
}

FLOORS = {"1": "Ground", "2": "First", "3": "Second", "4": "Third"}

# number, type, price per night, description
ROOMS = [
    ("101", "Standard", 6500, "A comfortable ground-floor room with warm interiors, a cozy queen bed and a peaceful garden-facing atmosphere."),
    ("102", "Standard", 6500, "Twin beds and a big window onto the garden; a quiet favourite with friends travelling together."),
    ("103", "Standard", 6500, "A bright corner room with a queen bed, close to the restaurant and reception."),
    ("201", "Deluxe", 8000, "A king bed, a sitting area and a long desk, with a view over the garden."),
    ("202", "Deluxe", 8000, "A spacious king room with a deep bathtub and morning light."),
    ("204", "Deluxe", 8000, "A spacious and thoughtfully furnished room with a king bed, elegant interiors and a dedicated space to relax."),
    ("301", "Family Suite", 11000, "Two connected rooms and a lounge: room for the whole family, with a separate space for the children."),
    ("302", "Family Suite", 11000, "A family suite with a king bed, two singles and a small dining table."),
    ("401", "Premium Suite", 15000, "Our top-floor suite with a private balcony facing the lake and the mountains."),
    ("402", "Premium Suite", 15000, "A large suite with a balcony, a bathtub with a view and a separate lounge."),
]
MAINTENANCE_ROOMS = {"402"}

# Shown on the home page.
FEATURED_DISHES = {"Dal Bhat Set", "Sekuwa, Timur Salt", "Chicken Momo", "Juju Dhau"}

# category: [(name, price, description)]
MENU = {
    "Starters & Momo": [
        ("Chicken Momo", 350, "Ten steamed dumplings with tomato and sesame achar."),
        ("Veg Momo", 280, "Cabbage, paneer and spring onion, steamed and served with achar."),
        ("Jhol Momo", 380, "Chicken momo in a warm, tangy sesame and tomato broth."),
        ("Sukuti Sadeko", 420, "Dried buffalo meat tossed with onion, chilli and mustard oil."),
    ],
    "Main Course": [
        ("Dal Bhat Set", 450, "Rice, lentil soup, seasonal vegetables, pickle and greens. Refills on rice and dal."),
        ("Chicken Khana Set", 600, "Dal bhat with a home-style chicken curry."),
        ("Mutton Thakali Set", 850, "A Thakali set with mutton curry, buckwheat dhido on request."),
        ("Veg Thakali Set", 550, "A Thakali set with paneer and two seasonal vegetables."),
    ],
    "Tandoor & Grill": [
        ("Sekuwa, Timur Salt", 780, "Charcoal-grilled meat skewers seasoned with Sichuan pepper salt."),
        ("Chicken Tikka", 650, "Yoghurt-marinated chicken from the tandoor, with mint chutney."),
        ("Paneer Tikka", 550, "Spiced paneer, peppers and onion from the tandoor."),
        ("Garlic Naan", 120, "Fresh from the tandoor, brushed with garlic butter."),
    ],
    "Sweets & Desserts": [
        ("Juju Dhau", 220, "The king of curds, from Bhaktapur, sweet and creamy."),
        ("Kheer", 180, "Rice pudding slow-cooked with milk, cardamom and cashews."),
        ("Sel Roti with Yogurt", 200, "Crisp rice-flour rings with plain yogurt."),
    ],
    "Drinks": [
        ("Masala Chiya", 90, "Milky tea brewed with ginger and spices."),
        ("Lemon Honey Ginger", 150, "Hot, with fresh lemon, local honey and ginger."),
        ("Sweet Lassi", 180, "Chilled yogurt drink."),
        ("Fresh Lime Soda", 160, "Sweet, salted or mixed."),
    ],
}

# number, seats, location
TABLES = [
    ("T1", 2, "Window"), ("T2", 2, "Window"), ("T3", 4, "Indoor"),
    ("T4", 4, "Garden"), ("T5", 6, "Garden"), ("T6", 8, "Private room"),
]

# name, fee, minimum order, minutes
ZONES = [
    ("Lakeside", 100, 500, 30, "Within 2 km of the hotel."),
    ("Town Centre", 150, 800, 40, "The town centre and the old bazaar."),
    ("Airport area", 250, 1200, 50, "Around the airport and the highway."),
]

DEMO_STAFF = [
    # username, role, first name, last name
    ("demo-guest", Role.CUSTOMER, "Demo", "Guest"),
    ("demo-frontdesk", Role.HOTEL_STAFF, "Front", "Desk"),
    ("demo-kitchen", Role.RESTAURANT_STAFF, "Kitchen", "Team"),
]
DEMO_USERNAMES = [u for u, *_ in DEMO_STAFF]

# Guests who appear in the sample bookings. They can't log in, and their
# addresses use a reserved domain that never receives mail.
GUESTS = [
    ("anisha", "Anisha", "Gurung", "+977 9800000101"),
    ("rohan", "Rohan", "Shrestha", "+977 9800000102"),
    ("emma", "Emma", "Clarke", "+44 7700 900123"),
    ("kenji", "Kenji", "Sato", "+81 90 0000 0104"),
    ("priya", "Priya", "Sharma", "+91 90000 00105"),
    ("lukas", "Lukas", "Weber", "+49 151 00000106"),
]



class Command(BaseCommand):
    help = "Reset the database to the demo hotel (deletes guests, bookings and orders)."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Actually delete and refill.")
        parser.add_argument("--password", help="Password for the demo logins (default: DEMO_PASSWORD).")
        parser.add_argument("--keep-days", type=int, default=30,
                            help="Delete real guest accounts unused for this many days (default 30).")

    def handle(self, *args, yes=False, password=None, keep_days=30, **options):
        password = password or os.environ.get("DEMO_PASSWORD", "")
        self.keep_days = keep_days
        doomed = {
            "room bookings": Reservation.objects.count(),
            "food orders": Order.objects.count(),
            "table bookings": TableReservation.objects.count(),
            f"guest accounts unused for {keep_days} days": self._stale_guests().count(),
        }
        summary = ", ".join(f"{n} {what}" for what, n in doomed.items())
        if not yes:
            self.stdout.write(
                f"This would delete {summary}, and replace the rooms, menu, tables and "
                "delivery zones with the demo set. Other accounts are kept.\n"
                "Run again with --yes to do it."
            )
            return
        if len(password) < 8:
            raise CommandError("Give the demo logins a password of 8+ characters: --password or DEMO_PASSWORD.")

        with transaction.atomic():
            self._clear()
            rooms = self._rooms()
            dishes = self._menu()
            tables, zones = self._restaurant()
            demo, guests = self._people(password)
            self._room_bookings(rooms, demo, guests)
            self._table_bookings(tables, demo, guests)
            self._orders(dishes, tables, zones, demo, guests)

        self.stdout.write(self.style.SUCCESS(
            f"Demo ready. Deleted {summary}. Now {Room.objects.count()} rooms, "
            f"{MenuItem.objects.count()} dishes, {Reservation.objects.count()} room bookings, "
            f"{TableReservation.objects.count()} table bookings, {Order.objects.count()} orders.\n"
            f"Demo logins: {', '.join(DEMO_USERNAMES)}"
        ))

    # ── Steps ──

    def _guests(self):
        return User.objects.filter(role=Role.CUSTOMER, is_superuser=False)

    def _stale_guests(self):
        """Real guests who haven't logged in (or, if they never did, signed
        up) within keep_days."""
        cutoff = timezone.now() - datetime.timedelta(days=self.keep_days)
        return (
            self._guests()
            .exclude(email__iendswith="@" + DEMO_DOMAIN)
            .filter(Q(last_login__lt=cutoff) | Q(last_login__isnull=True, date_joined__lt=cutoff))
        )

    def _clear(self):
        OrderItem.objects.all().delete()
        Order.objects.all().delete()
        TableReservation.objects.all().delete()
        Reservation.objects.all().delete()
        self._stale_guests().delete()
        self._guests().filter(email__iendswith="@" + DEMO_DOMAIN).delete()

    def _rooms(self):
        # Remember the photos before anything changes: by room number, and
        # one per room type for the new rooms.
        photo_by_number, photo_by_type = {}, {}
        for room in Room.objects.select_related("room_type").exclude(image=""):
            photo_by_number[room.room_number] = room.image.name
            photo_by_type.setdefault(room.room_type.name, room.image.name)
        # Types without a photo borrow the photo of the nearest type above
        # or below that has one.
        names = list(ROOM_TYPES)
        for i, name in enumerate(names):
            if name not in photo_by_type:
                nearby = sorted(names, key=lambda other: abs(names.index(other) - i))
                photo_by_type[name] = next((photo_by_type[o] for o in nearby if o in photo_by_type), "")

        numbers = [number for number, *_ in ROOMS]
        Room.objects.exclude(room_number__in=numbers).delete()
        RoomType.objects.exclude(name__in=ROOM_TYPES).filter(rooms__isnull=True).delete()

        types = {}
        for name, (occupancy, description, amenities) in ROOM_TYPES.items():
            types[name], _ = RoomType.objects.update_or_create(name=name, defaults={
                "max_occupancy": occupancy, "description": description,
                "amenities": amenities, "is_active": True,
            })
        rooms = {}
        for number, type_name, price, description in ROOMS:
            rooms[number], _ = Room.objects.update_or_create(room_number=number, defaults={
                "room_type": types[type_name],
                "price_per_night": Decimal(price),
                "description": description,
                "floor": FLOORS[number[0]],
                "status": Room.Status.MAINTENANCE if number in MAINTENANCE_ROOMS else Room.Status.AVAILABLE,
                "image": photo_by_number.get(number) or photo_by_type.get(type_name, ""),
            })
        return rooms

    def _menu(self):
        photos = {item.name: item.image.name for item in MenuItem.objects.exclude(image="")}
        wanted = {name for items in MENU.values() for name, *_ in items}
        MenuItem.objects.exclude(name__in=wanted).delete()
        FoodCategory.objects.exclude(name__in=MENU).delete()

        dishes = {}
        for category_name, items in MENU.items():
            category, _ = FoodCategory.objects.update_or_create(
                name=category_name, defaults={"is_active": True, "description": ""}
            )
            # A dish may have been moved to another category in the dashboard.
            MenuItem.objects.filter(name__in=[n for n, *_ in items]).exclude(category=category).delete()
            for name, price, description in items:
                dishes[name], _ = MenuItem.objects.update_or_create(
                    category=category, name=name, defaults={
                        "price": Decimal(price), "description": description,
                        "is_available": True, "image": photos.get(name, ""),
                        "is_featured": name in FEATURED_DISHES,
                    })
        return dishes

    def _restaurant(self):
        RestaurantTable.objects.exclude(table_number__in=[t for t, *_ in TABLES]).delete()
        tables = {}
        for number, seats, location in TABLES:
            tables[number], _ = RestaurantTable.objects.update_or_create(
                table_number=number, defaults={
                    "capacity": seats, "location": location,
                    "status": RestaurantTable.Status.AVAILABLE,
                })
        DeliveryZone.objects.exclude(name__in=[z for z, *_ in ZONES]).delete()
        zones = {}
        for name, fee, minimum, minutes, description in ZONES:
            zones[name], _ = DeliveryZone.objects.update_or_create(name=name, defaults={
                "delivery_fee": Decimal(fee), "minimum_order_amount": Decimal(minimum),
                "estimated_delivery_minutes": minutes, "description": description,
                "is_active": True,
            })
        return tables, zones

    def _people(self, password):
        demo = {}
        for username, role, first, last in DEMO_STAFF:
            user = User.objects.filter(username=username).first() or User(username=username)
            user.email = f"{username}@{DEMO_DOMAIN}"
            user.first_name, user.last_name, user.role = first, last, role
            user.is_active = user.email_verified = True
            user.is_superuser = False
            user.set_password(password)
            user.save()
            demo[username] = user
        guests = {}
        for key, first, last, phone in GUESTS:
            user = User(username=f"demo-guest-{key}", email=f"{key}@{DEMO_DOMAIN}",
                        first_name=first, last_name=last, phone_number=phone,
                        role=Role.CUSTOMER, email_verified=True)
            user.set_unusable_password()
            user.save()
            guests[key] = user
        return demo["demo-guest"], guests

    def _room_bookings(self, rooms, demo, guests):
        today = timezone.localdate()
        S = Reservation.Status
        # room, guest, from (days from today), nights, guests, status, request
        plan = [
            ("101", guests["emma"], -6, 3, 2, S.CHECKED_OUT, ""),
            ("202", demo, -12, 2, 2, S.CHECKED_OUT, ""),
            ("201", guests["kenji"], -2, 4, 1, S.CHECKED_IN, "Late check-out if possible."),
            ("301", guests["anisha"], -1, 4, 4, S.CHECKED_IN, "Extra bed for our youngest, please."),
            ("102", guests["lukas"], 0, 2, 2, S.CONFIRMED, "Arriving around 9 pm."),
            ("204", demo, 4, 3, 2, S.CONFIRMED, "A quiet room, please."),
            ("401", guests["rohan"], 3, 3, 2, S.PENDING, "It's our anniversary."),
            ("202", guests["priya"], 7, 3, 2, S.PENDING, ""),
            ("302", guests["emma"], 10, 5, 3, S.PENDING, ""),
            ("103", guests["priya"], 1, 2, 1, S.CANCELLED, ""),
        ]
        for number, guest, start, nights, people, status, request in plan:
            check_in = today + datetime.timedelta(days=start)
            booking = Reservation.objects.create(
                customer=guest, room=rooms[number], guests=people,
                check_in=check_in, check_out=check_in + datetime.timedelta(days=nights),
                special_requests=request,
            )
            Reservation.objects.filter(pk=booking.pk).update(status=status)
            if status == S.CHECKED_IN:
                Room.objects.filter(pk=rooms[number].pk).update(status=Room.Status.OCCUPIED)

    def _table_bookings(self, tables, demo, guests):
        today = timezone.localdate()
        S = TableReservation.Status
        # guest, days from today, time, party, table, status, notes
        plan = [
            (guests["emma"], -1, (19, 30), 2, "T1", S.COMPLETED, ""),
            (guests["kenji"], -1, (20, 30), 1, "T2", S.NO_SHOW, ""),
            (guests["anisha"], 0, (13, 0), 4, "T4", S.COMPLETED, "High chair, please."),
            (guests["lukas"], 0, (19, 30), 2, "T1", S.CONFIRMED, "Window table if possible."),
            (demo, 0, (20, 30), 4, "T3", S.CONFIRMED, ""),
            (guests["rohan"], 0, (21, 30), 6, None, S.PENDING, "Birthday dinner."),
            (guests["priya"], 1, (12, 0), 2, None, S.PENDING, ""),
            (guests["kenji"], 2, (18, 30), 8, "T6", S.CONFIRMED, "Team dinner."),
            (guests["emma"], 3, (19, 30), 2, None, S.CANCELLED, ""),
        ]
        for guest, day, (hour, minute), party, table, status, notes in plan:
            TableReservation.objects.create(
                customer=guest, name=guest.get_full_name(), phone=guest.phone_number or "+977 9800000100",
                date=today + datetime.timedelta(days=day), time=datetime.time(hour, minute),
                guests=party, table=tables[table] if table else None, notes=notes, status=status,
            )

    def _orders(self, dishes, tables, zones, demo, guests):
        now = timezone.now()
        S, F, D = Order.Status, Order.FulfillmentType, Order.DeliveryStatus
        # guest, minutes ago, how, table or zone, items, status, delivery status
        plan = [
            (guests["kenji"], 8, F.DINE_IN, "T2", [("Chicken Momo", 1), ("Masala Chiya", 2)], S.PENDING, None),
            (demo, 15, F.DELIVERY, "Lakeside", [("Dal Bhat Set", 2), ("Sweet Lassi", 2)], S.PENDING, None),
            (guests["anisha"], 25, F.DINE_IN, "T4", [("Chicken Khana Set", 2), ("Veg Momo", 1), ("Kheer", 2)], S.PREPARING, None),
            (guests["lukas"], 35, F.TAKEAWAY, None, [("Sekuwa, Timur Salt", 1), ("Garlic Naan", 2)], S.READY, None),
            (guests["priya"], 50, F.DELIVERY, "Town Centre", [("Mutton Thakali Set", 1), ("Jhol Momo", 1)], S.READY, D.OUT_FOR_DELIVERY),
            (guests["emma"], 60 * 20, F.DINE_IN, "T1", [("Paneer Tikka", 1), ("Fresh Lime Soda", 2)], S.COMPLETED, None),
            (guests["rohan"], 60 * 22, F.DELIVERY, "Airport area", [("Chicken Tikka", 2), ("Garlic Naan", 3)], S.COMPLETED, D.DELIVERED),
            (demo, 60 * 26, F.TAKEAWAY, None, [("Juju Dhau", 2)], S.CANCELLED, None),
        ]
        for guest, minutes_ago, how, where, items, status, delivery in plan:
            order = Order(customer=guest, fulfillment_type=how)
            if how == F.DINE_IN:
                order.table = tables[where]
            elif how == F.DELIVERY:
                order.delivery_zone = zones[where]
                order.recipient_name = guest.get_full_name()
                order.delivery_phone = guest.phone_number or "+977 9800000100"
                order.delivery_address = "Lakeside Road, near the boat station"
            order.save()
            for name, quantity in items:
                OrderItem.objects.create(order=order, menu_item=dishes[name], quantity=quantity)
            changes = {"status": status, "created_at": now - datetime.timedelta(minutes=minutes_ago)}
            if delivery:
                changes["delivery_status"] = delivery
            if status == S.COMPLETED:
                changes["payment_status"] = Order.PaymentStatus.PAID
            Order.objects.filter(pk=order.pk).update(**changes)
