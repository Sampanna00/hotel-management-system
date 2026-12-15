
import re
from urllib.parse import urlparse
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token


class CustomUserModelTests(TestCase):
    """
    Automated tests for the custom user model and manager.
    """

    def create_user(self, **kwargs):
        suffix = uuid4().hex[:8]

        data = {
            "username": f"user_{suffix}",
            "email": f"user_{suffix}@example.com",
            "password": "TemporaryTestPassword123!",
        }

        data.update(kwargs)

        return get_user_model().objects.create_user(**data)

    def test_default_role_is_customer(self):
        user = self.create_user()

        self.assertEqual(
            user.role,
            get_user_model().Role.CUSTOMER,
        )

        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_user_can_have_a_phone_number(self):
        user = self.create_user(
            phone_number="9800000000",
        )

        self.assertEqual(user.phone_number, "9800000000")

    def test_all_defined_roles_can_be_assigned(self):
        User = get_user_model()

        roles = [
            User.Role.ADMIN,
            User.Role.HOTEL_STAFF,
            User.Role.RESTAURANT_STAFF,
            User.Role.CUSTOMER,
        ]

        for role in roles:
            with self.subTest(role=role):
                user = self.create_user(role=role)

                self.assertEqual(user.role, role)

    def test_superuser_is_created_with_admin_role(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]

        user = User.objects.create_superuser(
            username=f"admin_{suffix}",
            email=f"admin_{suffix}@example.com",
            password="TemporaryAdminPassword123!",
        )

        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_superuser_role_is_forced_to_admin(self):
        User = get_user_model()
        suffix = uuid4().hex[:8]

        user = User.objects.create_superuser(
            username=f"forced_admin_{suffix}",
            email=f"forced_admin_{suffix}@example.com",
            password="TemporaryAdminPassword123!",
            role=User.Role.CUSTOMER,
        )

        self.assertEqual(user.role, User.Role.ADMIN)

    def test_duplicate_email_is_rejected_by_database(self):
        User = get_user_model()
        email = f"duplicate_{uuid4().hex[:8]}@example.com"

        self.create_user(email=email)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username=f"second_{uuid4().hex[:8]}",
                    email=email,
                    password="TemporaryTestPassword123!",
                )

    def test_invalid_role_is_rejected_by_model_validation(self):
        user = self.create_user()
        user.role = "INVALID_ROLE"

        with self.assertRaises(ValidationError) as error:
            user.full_clean()

        self.assertIn("role", error.exception.message_dict)

    def test_password_is_hashed(self):
        password = "TemporaryTestPassword123!"

        user = self.create_user(password=password)

        self.assertNotEqual(user.password, password)
        self.assertTrue(user.check_password(password))

    def test_string_representation(self):
        user = self.create_user()

        expected = f"{user.username} (Customer)"

        self.assertEqual(str(user), expected)


class VerificationStatusTests(TestCase):
    """
    The "check your email" page notices when the link has been clicked.
    """

    def setUp(self):
        suffix = uuid4().hex[:8]
        self.user = get_user_model().objects.create_user(
            username=f"pending_{suffix}",
            email=f"pending_{suffix}@example.com",
            password="TemporaryTestPassword123!",
        )
        session = self.client.session
        session["pending_user"] = self.user.pk
        session["pending_email"] = self.user.email
        session.save()

    def verify(self):
        self.user.email_verified = True
        self.user.save(update_fields=["email_verified"])

    def test_status_is_false_before_verifying(self):
        response = self.client.get(reverse("accounts:verification_status"))
        self.assertEqual(response.json(), {"verified": False})

    def test_status_is_true_after_verifying(self):
        self.verify()
        response = self.client.get(reverse("accounts:verification_status"))
        self.assertEqual(response.json(), {"verified": True})

    def test_status_is_false_without_a_pending_signup(self):
        self.verify()
        self.client.session.flush()
        self.client.cookies.clear()
        response = self.client.get(reverse("accounts:verification_status"))
        self.assertEqual(response.json(), {"verified": False})

    def test_status_after_resend_from_login_page(self):
        # A fresh browser that only used "Resend" knows the email, not the account.
        self.client.cookies.clear()
        self.client.post(
            reverse("accounts:resend_verification"), {"email": self.user.email}
        )
        self.assertNotIn("pending_user", self.client.session)
        url = reverse("accounts:verification_status")
        self.assertEqual(self.client.get(url).json(), {"verified": False})
        self.verify()
        self.assertEqual(self.client.get(url).json(), {"verified": True})

    def test_resend_for_other_address_forgets_signup_account(self):
        self.client.post(
            reverse("accounts:resend_verification"), {"email": "other@example.com"}
        )
        self.assertNotIn("pending_user", self.client.session)
        self.assertEqual(self.client.session["pending_email"], "other@example.com")

    def test_check_email_page_shows_while_unverified(self):
        response = self.client.get(reverse("accounts:check_email"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.user.email)

    def test_check_email_redirects_to_login_once_verified(self):
        self.verify()
        response = self.client.get(reverse("accounts:check_email"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("pending_user", self.client.session)
        self.assertNotIn("pending_email", self.client.session)

    def test_verify_link_marks_user_verified(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = email_verification_token.make_token(self.user)
        response = self.client.get(
            reverse("accounts:verify_email", args=[uid, token])
        )
        self.assertRedirects(response, reverse("accounts:login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_verified)


class PasswordResetTests(TestCase):
    """
    "Forgot password?": request a link, follow it, choose a new password.
    """

    def setUp(self):
        suffix = uuid4().hex[:8]
        self.user = get_user_model().objects.create_user(
            username=f"forgetful_{suffix}",
            email=f"forgetful_{suffix}@example.com",
            password="OldPassword123!xyz",
        )
        self.request_url = reverse("accounts:password_reset")

    def request_link(self, email=None):
        return self.client.post(self.request_url, {"email": email or self.user.email})

    def emailed_link(self):
        match = re.search(r"https?://\S+", mail.outbox[-1].body)
        return urlparse(match.group(0)).path

    def test_login_page_links_to_forgot_password(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertContains(response, self.request_url)

    def test_known_email_gets_a_link(self):
        response = self.request_link()
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        self.assertIn("/accounts/password-reset/", mail.outbox[0].body)

    def test_unknown_email_looks_the_same_but_sends_nothing(self):
        response = self.request_link("nobody-here@example.com")
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_second_request_within_a_minute_is_not_sent(self):
        self.request_link()
        response = self.request_link()
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

    def test_link_sets_new_password_and_confirms_email(self):
        self.request_link()
        # Django swaps the token for a session marker, then shows the form.
        response = self.client.get(self.emailed_link(), follow=True)
        self.assertContains(response, "Choose a new password")
        form_url = response.redirect_chain[-1][0]

        response = self.client.post(form_url, {
            "new_password1": "BrandNewPassword456!",
            "new_password2": "BrandNewPassword456!",
        })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNewPassword456!"))
        self.assertTrue(self.user.email_verified)

        # Now they can log in.
        response = self.client.post(reverse("accounts:login"), {
            "username": self.user.email,
            "password": "BrandNewPassword456!",
        })
        self.assertEqual(response.status_code, 302)

    def test_link_works_only_once(self):
        self.request_link()
        link = self.emailed_link()
        response = self.client.get(link, follow=True)
        self.client.post(response.redirect_chain[-1][0], {
            "new_password1": "BrandNewPassword456!",
            "new_password2": "BrandNewPassword456!",
        })

        self.client.logout()
        response = self.client.get(link, follow=True)
        self.assertContains(response, "Link not valid")

    def test_sent_page_moves_on_when_the_link_is_used_on_another_device(self):
        self.request_link()  # on the laptop
        status_url = reverse("accounts:password_reset_status")
        sent_url = reverse("accounts:password_reset_done")
        self.assertContains(self.client.get(sent_url), status_url)  # page checks in the background
        self.assertEqual(self.client.get(status_url).json(), {"changed": False})

        phone = Client()
        response = phone.get(self.emailed_link(), follow=True)
        phone.post(response.redirect_chain[-1][0], {
            "new_password1": "BrandNewPassword456!",
            "new_password2": "BrandNewPassword456!",
        })

        self.assertEqual(self.client.get(status_url).json(), {"changed": True})
        response = self.client.get(sent_url, follow=True)
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertContains(response, "Your password has been changed")

    def test_sent_page_is_the_same_for_unknown_emails(self):
        self.request_link("nobody-here@example.com")
        status_url = reverse("accounts:password_reset_status")
        self.assertContains(self.client.get(reverse("accounts:password_reset_done")), status_url)
        self.assertEqual(self.client.get(status_url).json(), {"changed": False})

    def test_mismatched_passwords_are_rejected(self):
        self.request_link()
        response = self.client.get(self.emailed_link(), follow=True)
        response = self.client.post(response.redirect_chain[-1][0], {
            "new_password1": "BrandNewPassword456!",
            "new_password2": "SomethingElse789!",
        })
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("OldPassword123!xyz"))
