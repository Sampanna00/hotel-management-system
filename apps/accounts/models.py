from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class CustomUserManager(UserManager):

    def create_superuser(self, username, email=None, password=None, **extra_fields):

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

    objects = CustomUserManager()

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"