
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase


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
