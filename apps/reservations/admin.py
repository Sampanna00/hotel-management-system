from django.contrib import admin

from apps.accounts.admin_permissions import RoleBasedAdminMixin
from apps.accounts.models import CustomUser

from .models import Reservation


@admin.register(Reservation)
class ReservationAdmin(RoleBasedAdminMixin, admin.ModelAdmin):

    allowed_roles = (CustomUser.Role.HOTEL_STAFF,)

    list_display = (
        "booking_number",
        "customer",
        "room",
        "check_in",
        "check_out",
        "guests",
        "status",
        "total_amount",
        "created_at",
    )

    list_filter = (
        "status",
        "check_in",
        "check_out",
        "created_at",
    )

    search_fields = (
        "booking_number",
        "customer__username",
        "customer__email",
        "room__room_number",
        "room__room_type__name",
    )

    list_select_related = (
        "customer",
        "room",
        "room__room_type",
    )

    autocomplete_fields = (
        "customer",
        "room",
    )

    readonly_fields = (
        "booking_number",
        "price_per_night",
        "total_amount",
        "created_at",
        "updated_at",
        "number_of_nights",
    )

    ordering = (
        "-created_at",
    )

    date_hierarchy = "created_at"

    fieldsets = (
        (
            "Booking Information",
            {
                "fields": (
                    "booking_number",
                    "customer",
                    "room",
                    "status",
                )
            },
        ),
        (
            "Stay Details",
            {
                "fields": (
                    "check_in",
                    "check_out",
                    "number_of_nights",
                    "guests",
                )
            },
        ),
        (
            "Pricing",
            {
                "fields": (
                    "price_per_night",
                    "total_amount",
                )
            },
        ),
        (
            "Additional Information",
            {
                "fields": (
                    "special_requests",
                )
            },
        ),
        (
            "Timestamps",
            {
                "classes": ("collapse",),
                "fields": (
                    "created_at",
                    "updated_at",
                )
            },
        ),
    )