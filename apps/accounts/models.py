from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models import Q


class CustomUserManager(UserManager):

    def create_user(self, username, email=None, password=None, **extra_fields):
        # Email is unique and required. An empty value would be stored
        # as "" and the second such user would break uniqueness.
        if not email:
            raise ValueError("An email address is required.")

        return super().create_user(
            username=username,
            email=email,
            password=password,
            **extra_fields
        )

    def create_superuser(self, username, email=None, password=None, **extra_fields):

        if not email:
            raise ValueError("An email address is required.")

        # Every superuser must have the Administrator role.
        extra_fields["role"] = "ADMIN"

        return super().create_superuser(
            username=username,
            email=email,
            password=password,
            **extra_fields
        )


class CustomUser(AbstractUser):

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        HOTEL_STAFF = "HOTEL_STAFF", "Hotel Staff"
        RESTAURANT_STAFF = "RESTAURANT_STAFF", "Restaurant Staff"
        CUSTOMER = "CUSTOMER", "Customer"

    # Make email addresses unique.
    email = models.EmailField(unique=True)

    # Additional customer and staff information.
    phone_number = models.CharField(
        max_length=20,
        blank=True
    )

    # User's application role.
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.CUSTOMER
    )

    email_verified = models.BooleanField(
        default=False,
        help_text="True once the user has clicked the link we emailed them."
    )

    objects = CustomUserManager()

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"

        constraints = [
            models.CheckConstraint(
                condition=Q(
                    role__in=[
                        "ADMIN",
                        "HOTEL_STAFF",
                        "RESTAURANT_STAFF",
                        "CUSTOMER",
                    ]
                ),
                name="user_role_valid"
            ),
        ]

    def save(self, *args, **kwargs):
        # Case-insensitive email uniqueness: store it lowercase.
        if self.email:
            self.email = self.email.strip().lower()

        # A superuser is always an Administrator, even when created
        # by ticking the box in the admin instead of createsuperuser.
        if self.is_superuser:
            self.role = self.Role.ADMIN

        # Staff status follows the role: staff can open the Django admin
        # (each page there still checks the role), customers can't.
        self.is_staff = self.is_superuser or self.role != self.Role.CUSTOMER

        if self.is_superuser or self.is_staff or self.role != self.Role.CUSTOMER:
            self.email_verified = True

        super().save(*args, **kwargs)

    # Convenience helpers for views and templates.
    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER

    @property
    def is_hotel_staff(self):
        return self.role == self.Role.HOTEL_STAFF

    @property
    def is_restaurant_staff(self):
        return self.role == self.Role.RESTAURANT_STAFF

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"