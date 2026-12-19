import datetime
from decimal import Decimal
from unittest import mock
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.money import amount, money
from apps.core.views import server_error
from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import FoodCategory, MenuItem, Order, RestaurantTable, TableReservation
from config.branding import COLOURS, load_hotel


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


class SeoTests(TestCase):
    """Search engines see the public pages, with good data, and skip the private ones."""

    def setUp(self):
        suffix = uuid4().hex[:8]
        room_type = RoomType.objects.create(name=f"Deluxe {suffix}", max_occupancy=3)
        self.room = Room.objects.create(
            room_number=f"S-{suffix}", room_type=room_type, price_per_night=Decimal("4500.00")
        )
        category = FoodCategory.objects.create(name=f"Sets {suffix}")
        self.dish = MenuItem.objects.create(category=category, name="Dal Bhat", price=Decimal("450.00"))

    def structured_data(self, response):
        import json, re
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', response.content.decode(), re.S)
        return [json.loads(block) for block in blocks]

    def test_robots_txt_blocks_private_areas_and_points_to_the_sitemap(self):
        response = self.client.get("/robots.txt")
        self.assertEqual(response["Content-Type"], "text/plain")
        body = response.content.decode()
        for path in ("/admin/", "/dashboard/", "/accounts/", "/restaurant/checkout/"):
            self.assertIn(f"Disallow: {path}", body)
        self.assertIn("Sitemap: http://testserver/sitemap.xml", body)

    def test_sitemap_lists_public_pages_and_rooms(self):
        body = self.client.get("/sitemap.xml").content.decode()
        for url in (reverse("core:home"), reverse("hotel:room_list"), reverse("restaurant:menu"),
                    reverse("hotel:room_detail", args=[self.room.pk])):
            self.assertIn(f"<loc>http://testserver{url}</loc>", body)
        self.assertNotIn("/dashboard/", body)

    def test_public_pages_are_indexable_with_canonical_and_preview(self):
        response = self.client.get(reverse("hotel:room_list"))
        self.assertContains(response, '<link rel="canonical" href="http://testserver/rooms/">')
        self.assertContains(response, 'property="og:image" content="http://testserver/static/images/share-cover.jpg"')
        self.assertNotContains(response, 'name="robots" content="noindex')

    def test_private_pages_tell_search_engines_to_skip_them(self):
        for url in (reverse("accounts:login"), reverse("restaurant:cart")):
            response = self.client.get(url)
            self.assertContains(response, '<meta name="robots" content="noindex, nofollow">')
            self.assertNotContains(response, 'rel="canonical"')

    def test_home_describes_the_hotel(self):
        data = self.structured_data(self.client.get(reverse("core:home")))
        self.assertEqual(data[0]["@type"], "Hotel")
        self.assertIn("Rs. 4,500", data[0]["priceRange"])

    def test_room_page_describes_the_room(self):
        response = self.client.get(reverse("hotel:room_detail", args=[self.room.pk]))
        data = self.structured_data(response)[0]
        self.assertEqual(data["@type"], "HotelRoom")
        self.assertEqual(data["occupancy"]["maxValue"], 3)
        self.assertContains(response, "Rs. 4,500 a night")

    def test_menu_lists_dishes_with_prices(self):
        data = self.structured_data(self.client.get(reverse("restaurant:menu")))[0]
        items = [i for s in data["hasMenu"]["hasMenuSection"] for i in s["hasMenuItem"]]
        self.assertIn({"@type": "Offer", "price": "450.00", "priceCurrency": "NPR"},
                      [i["offers"] for i in items if i["name"] == "Dal Bhat"])

    def test_structured_data_cannot_break_out_of_its_script_tag(self):
        self.dish.description = "</script><script>alert(1)</script>"
        self.dish.save()
        body = self.client.get(reverse("restaurant:menu")).content.decode()
        self.assertNotIn("<script>alert(1)", body)


class BrevoBackendTests(SimpleTestCase):
    def _send(self, message, status=201):
        from apps.core.email_backends import BrevoEmailBackend

        response = mock.MagicMock()
        response.__enter__.return_value = response
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            sent = BrevoEmailBackend(api_key="test-key").send_messages([message])
        return sent, urlopen

    def test_sends_the_message_to_brevo(self):
        import json

        message = mail.EmailMessage(
            "Your booking", "See you soon.", "ABC Hotel <stay@example.com>",
            ["Guest <guest@example.com>"], reply_to=["desk@example.com"],
        )
        sent, urlopen = self._send(message)
        self.assertEqual(sent, 1)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(request.get_header("Api-key"), "test-key")
        body = json.loads(request.data)
        self.assertEqual(body["sender"], {"name": "ABC Hotel", "email": "stay@example.com"})
        self.assertEqual(body["to"], [{"name": "Guest", "email": "guest@example.com"}])
        self.assertEqual(body["replyTo"], {"email": "desk@example.com"})
        self.assertEqual(body["subject"], "Your booking")
        self.assertEqual(body["textContent"], "See you soon.")

    def test_a_refused_email_raises_unless_silent(self):
        import io
        import urllib.error

        from apps.core.email_backends import BrevoEmailBackend

        error = urllib.error.HTTPError(
            "url", 400, "Bad Request", {}, io.BytesIO(b'{"message":"sender not valid"}')
        )
        message = mail.EmailMessage("Hi", "Body", "a@example.com", ["b@example.com"])
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesMessage(RuntimeError, "sender not valid"):
                BrevoEmailBackend(api_key="k").send_messages([message])
            self.assertEqual(
                BrevoEmailBackend(api_key="k", fail_silently=True).send_messages([message]), 0
            )


class SeedDemoTests(TestCase):
    def test_without_yes_nothing_changes(self):
        guest = get_user_model().objects.create_user(
            username=f"g_{uuid4().hex[:8]}", email=f"g_{uuid4().hex[:8]}@example.com", password="x"
        )
        call_command("seed_demo", stdout=mock.MagicMock())
        self.assertTrue(get_user_model().objects.filter(pk=guest.pk).exists())
        self.assertFalse(Room.objects.filter(room_number="401").exists())

    def test_needs_a_password(self):
        with mock.patch.dict("os.environ", {"DEMO_PASSWORD": ""}):
            with self.assertRaises(CommandError):
                call_command("seed_demo", yes=True, stdout=mock.MagicMock())

    def test_builds_the_demo_and_can_run_again(self):
        User = get_user_model()
        admin = User.objects.create_superuser(
            username=f"a_{uuid4().hex[:8]}", email=f"a_{uuid4().hex[:8]}@example.com", password="x"
        )
        guest = User.objects.create_user(
            username=f"g_{uuid4().hex[:8]}", email=f"g_{uuid4().hex[:8]}@example.com", password="x"
        )
        for _ in range(2):
            call_command("seed_demo", yes=True, password="demo-pass-123", stdout=mock.MagicMock())
            self.assertEqual(Room.objects.count(), 10)
            self.assertEqual(MenuItem.objects.count(), 19)
            self.assertEqual(Reservation.objects.count(), 10)
            self.assertEqual(TableReservation.objects.count(), 9)
            self.assertEqual(Order.objects.count(), 8)
        self.assertTrue(User.objects.filter(pk=admin.pk).exists())
        self.assertTrue(User.objects.filter(pk=guest.pk).exists())  # signed up just now
        self.assertTrue(User.objects.get(username="demo-frontdesk").check_password("demo-pass-123"))
        self.assertEqual(Room.objects.get(room_number="201").status, Room.Status.OCCUPIED)
        delivery = Order.objects.get(fulfillment_type="DELIVERY", status="PENDING")
        self.assertEqual(delivery.total_amount, Decimal("1360.00"))  # 2x450 + 2x180 + 100

    def test_real_accounts_stay_but_lose_their_bookings_unless_unused(self):
        User = get_user_model()
        call_command("seed_demo", yes=True, password="demo-pass-123", stdout=mock.MagicMock())
        recent = User.objects.create_user(
            username=f"r_{uuid4().hex[:8]}", email=f"r_{uuid4().hex[:8]}@example.com", password="x"
        )
        recent.last_login = timezone.now() - datetime.timedelta(days=3)
        recent.save()
        stale = User.objects.create_user(
            username=f"s_{uuid4().hex[:8]}", email=f"s_{uuid4().hex[:8]}@example.com", password="x"
        )
        User.objects.filter(pk=stale.pk).update(date_joined=timezone.now() - datetime.timedelta(days=40))
        room = Room.objects.get(room_number="103")
        start = timezone.localdate() + datetime.timedelta(days=20)
        Reservation.objects.create(customer=recent, room=room, guests=1, check_in=start,
                                   check_out=start + datetime.timedelta(days=1))

        call_command("seed_demo", yes=True, password="demo-pass-123", stdout=mock.MagicMock())
        self.assertTrue(User.objects.filter(pk=recent.pk).exists())
        self.assertFalse(Reservation.objects.filter(customer=recent).exists())
        self.assertFalse(User.objects.filter(pk=stale.pk).exists())
        self.assertEqual(User.objects.filter(username__startswith="demo-guest-").count(), 6)

    def test_demo_guests_are_never_emailed(self):
        from apps.core.demo import deliverable

        self.assertFalse(deliverable("anisha@demo.abchotel.example"))
        self.assertTrue(deliverable("guest@gmail.com"))


class HomePickTests(TestCase):
    def setUp(self):
        self.std = RoomType.objects.create(name=f"Std {uuid4().hex[:6]}")
        self.dlx = RoomType.objects.create(name=f"Dlx {uuid4().hex[:6]}")
        self.ste = RoomType.objects.create(name=f"Ste {uuid4().hex[:6]}")
        n = uuid4().hex[:4]
        for no, t, price in [("1", self.std, 5000), ("2", self.std, 5000), ("3", self.std, 4800),
                             ("4", self.dlx, 9000), ("5", self.ste, 7000)]:
            Room.objects.create(room_number=f"{n}-{no}", room_type=t, price_per_night=Decimal(price))
        cat = FoodCategory.objects.create(name=f"Cat {uuid4().hex[:6]}")
        self.plain = [MenuItem.objects.create(category=cat, name=f"A{i}", price=100) for i in range(4)]
        self.star = MenuItem.objects.create(category=cat, name="Z star", price=100, is_featured=True)

    def test_one_room_per_type_cheapest_type_first(self):
        rooms = self.client.get(reverse("core:home")).context["rooms"]
        self.assertEqual([r.room_type for r in rooms], [self.std, self.ste, self.dlx])
        self.assertEqual(rooms[0].price_per_night, Decimal("4800"))

    def test_featured_dishes_come_first(self):
        dishes = self.client.get(reverse("core:home")).context["menu_items"]
        self.assertEqual(len(dishes), 4)
        self.assertEqual(dishes[0], self.star)

    def test_sold_out_featured_dish_is_not_shown(self):
        self.star.is_available = False
        self.star.save()
        dishes = self.client.get(reverse("core:home")).context["menu_items"]
        self.assertNotIn(self.star, dishes)


class DemoSiteTests(TestCase):
    @override_settings(DEMO_MODE=True, DEMO_PASSWORD="demo-pass-123")
    def test_demo_mode_shows_the_notice_and_logins(self):
        self.assertContains(self.client.get(reverse("core:home")), 'id="demobar"')
        login = self.client.get(reverse("accounts:login"))
        self.assertContains(login, 'data-demo-user="demo-frontdesk"')
        self.assertContains(login, "demo-pass-123")

    @override_settings(DEMO_MODE=False, DEMO_PASSWORD="demo-pass-123")
    def test_no_notice_or_logins_without_demo_mode(self):
        self.assertNotContains(self.client.get(reverse("core:home")), 'id="demobar"')
        self.assertNotContains(self.client.get(reverse("accounts:login")), "demo-pass-123")

    def test_demo_accounts_cannot_reset_their_password(self):
        from apps.accounts.forms import ResetRequestForm

        get_user_model().objects.create_user(
            username=f"demo-x{uuid4().hex[:6]}", email="x@demo.abchotel.example", password="x",
            email_verified=True,
        )
        self.assertEqual(list(ResetRequestForm().get_users("x@demo.abchotel.example")), [])

    def test_sign_up_refuses_demo_names_and_example_addresses(self):
        from apps.accounts.forms import RegisterForm

        form = RegisterForm(data={
            "username": "demo-kitchen", "first_name": "A", "last_name": "B",
            "email": "someone@demo.abchotel.example", "phone_number": "",
            "password1": "a-Long-pass-9876", "password2": "a-Long-pass-9876",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)
        self.assertIn("email", form.errors)


class BrandingTests(SimpleTestCase):
    """The hotel's details come from environment variables."""

    EVEREST = {
        "SITE_NAME": "Everest Lodge & Spa",
        "HOTEL_STREET": "12 Hill Road",
        "HOTEL_CITY": "Namche",
        "HOTEL_PHONE": "+977 1-234 5678",
        "HOTEL_CURRENCY": "usd",
        "HOTEL_CURRENCY_SYMBOL": "$",
        "HOTEL_CURRENCY_DECIMALS": "2",
        "HOTEL_COLOR_ACCENT": "#0A64C8",
        "HOTEL_BREAKFAST": "none",
        "HOTEL_DINNER": "17:00-21:00",
    }

    def test_nothing_set_gives_the_demo_hotel(self):
        for env in ({}, {"SITE_NAME": "", "HOTEL_PHONE": " "}):
            hotel = load_hotel(env)
            self.assertEqual(hotel["name"], "ABC Hotel")
            self.assertEqual((hotel["short_name"], hotel["name_rest"]), ("ABC", "Hotel"))
            self.assertEqual(hotel["currency_prefix"], "Rs. ")
            self.assertEqual(hotel["colour_css"], "")
            # Placeholder contact details are not given to search engines.
            self.assertEqual(hotel["schema"], {})

    def test_default_colours_match_the_stylesheet(self):
        css = (settings.BASE_DIR / "static/css/site.css").read_text()
        for name, colour in COLOURS.values():
            self.assertIn(f"--{name}:{colour}", css)
            rgb = ",".join(str(int(colour[i:i + 2], 16)) for i in (1, 3, 5))
            if f"var(--{name}-rgb)" in css:
                self.assertIn(f"--{name}-rgb:{rgb};", css)

    def test_own_details(self):
        hotel = load_hotel(self.EVEREST)
        self.assertEqual((hotel["short_name"], hotel["name_rest"]), ("Everest", "Lodge & Spa"))
        self.assertEqual(hotel["phone_link"], "+97712345678")
        self.assertIn("--brick:#0A64C8;--brick-rgb:10,100,200", hotel["colour_css"])
        self.assertEqual([m["name"] for m in hotel["meals"]], ["Lunch", "Dinner"])
        self.assertEqual(hotel["kitchen_closes"], "21:00")
        self.assertEqual([(r["time"], r["title"]) for r in hotel["day"]], [
            ("11:00", "Check-out"), ("12:00", "Lunch"), ("14:00", "Check-in"), ("17:00", "Dinner"),
        ])
        self.assertEqual(hotel["schema"]["address"]["addressLocality"], "Namche")

    def test_mistakes_are_named(self):
        for variable, value in [
            ("HOTEL_COLOR_INK", "red;}</style>"), ("HOTEL_LUNCH", "noon"),
            ("HOTEL_CHECKIN_TIME", "2pm"), ("HOTEL_TABLE_TIMES", "12:00,late"),
            ("HOTEL_LOGO_URL", "javascript:alert(1)"), ("HOTEL_CURRENCY_DECIMALS", "x"),
        ]:
            with self.subTest(variable), self.assertRaisesMessage(ImproperlyConfigured, variable):
                load_hotel({variable: value})

    def test_prices(self):
        self.assertEqual(money(Decimal("4500.50")), "Rs. 4,501")
        self.assertEqual(money(None), "")
        with override_settings(HOTEL=load_hotel(self.EVEREST)):
            self.assertEqual(money(Decimal("4500.5")), "$4,500.50")
            self.assertEqual(amount(0), "0.00")

    def test_error_page_and_favicon_use_the_hotel(self):
        with override_settings(HOTEL=load_hotel(self.EVEREST)):
            page = server_error(None)
            self.assertEqual(page.status_code, 500)
            self.assertContains(page, "Everest Lodge &amp; Spa", status_code=500)
            self.assertContains(page, "--brick:#0A64C8", status_code=500)
            self.assertContains(self.client.get("/favicon.svg"), "#0A64C8")

    def test_email_subject_is_not_html_escaped(self):
        subject = render_to_string("accounts/email/password_reset_subject.txt",
                                   {"hotel": load_hotel(self.EVEREST)})
        self.assertEqual(subject.strip(), "Reset your password - Everest Lodge & Spa")


class LegalPagesTests(TestCase):
    def test_pages_show_the_hotels_details(self):
        hotel = load_hotel({"SITE_NAME": "Everest Lodge", "HOTEL_EMAIL": "hi@everest.example",
                            "HOTEL_CHECKIN_TIME": "15:30"})
        with override_settings(HOTEL=hotel):
            for name in ("core:privacy", "core:terms"):
                response = self.client.get(reverse(name))
                self.assertContains(response, "Everest Lodge")
                self.assertContains(response, "mailto:hi@everest.example")
                self.assertNotContains(response, "ABC")
            self.assertContains(response, "Check-in is from 15:30")

    def test_demo_wording_only_on_the_demo(self):
        for demo in (True, False):
            with override_settings(DEMO_MODE=demo):
                for name in ("core:privacy", "core:terms"):
                    with self.subTest(name=name, demo=demo):
                        body = self.client.get(reverse(name)).content.decode()
                        self.assertEqual("This is a demo site." in body, demo)

    def test_privacy_names_brevo_only_when_used(self):
        for key in ("", "a-key"):
            with override_settings(BREVO_API_KEY=key):
                body = self.client.get(reverse("core:privacy")).content.decode()
                self.assertEqual("Brevo" in body, bool(key))

    def test_linked_from_footers_and_sign_up(self):
        for page in ("core:home", "hotel:room_list", "restaurant:menu", "accounts:register"):
            response = self.client.get(reverse(page))
            for name in ("core:privacy", "core:terms"):
                self.assertContains(response, f'href="{reverse(name)}"')


class LoginPageNameTests(TestCase):
    def test_login_page_shows_the_hotel_not_the_web_address(self):
        # Django's login view has a site_name of its own (the host name).
        self.assertContains(self.client.get(reverse("accounts:login")),
                            f"<title>Log in · {settings.SITE_NAME}</title>")


class FaviconTests(SimpleTestCase):
    def test_favicon_redirects_to_the_svg(self):
        response = self.client.get("/favicon.ico")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("favicon.svg"))
