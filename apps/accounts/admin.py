from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .admin_permissions import RoleBasedAdminMixin
from .models import CustomUser


@admin.register(CustomUser)
class CustomUserAdmin(RoleBasedAdminMixin, UserAdmin):

    allowed_roles = ()

    # Set automatically from the role when the user is saved.
    readonly_fields = ("is_staff",)

    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "phone_number",
        "is_staff",
        "is_active",
    )

    list_filter = (
        "role",
        "is_staff",
        "is_active",
        "is_superuser",
    )

    search_fields = (
        "username",
        "email",
        "first_name",
        "last_name",
        "phone_number",
    )

    ordering = ("username",)

    fieldsets = UserAdmin.fieldsets + (
        (
            "Hotel Management Information",
            {
                "fields": (
                    "role",
                    "phone_number",
                )
            },
        ),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        (
            "Hotel Management Information",
            {
                "fields": (
                    "email",
                    "role",
                    "phone_number",
                )
            },
        ),
    )