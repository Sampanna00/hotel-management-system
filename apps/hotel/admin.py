from django.contrib import admin

from apps.accounts.admin_permissions import RoleBasedAdminMixin
from apps.accounts.models import CustomUser

from .models import Room, RoomType


@admin.register(RoomType)
class RoomTypeAdmin(RoleBasedAdminMixin, admin.ModelAdmin):

    allowed_roles = (CustomUser.Role.HOTEL_STAFF,)

    list_display = (
        "name",
        "max_occupancy",
        "is_active",
        "created_at",
    )

    list_filter = (
        "is_active",
    )

    search_fields = (
        "name",
        "description",
        "amenities",
    )

    ordering = ("name",)

    readonly_fields = (
        "created_at",
        "updated_at",
    )


@admin.register(Room)
class RoomAdmin(RoleBasedAdminMixin, admin.ModelAdmin):

    allowed_roles = (CustomUser.Role.HOTEL_STAFF,)

    list_display = (
        "room_number",
        "room_type",
        "price_per_night",
        "floor",
        "status",
    )

    list_filter = (
        "room_type",
        "status",
        "floor",
    )

    search_fields = (
        "room_number",
        "description",
        "room_type__name",
    )

    list_select_related = (
        "room_type",
    )

    autocomplete_fields = (
        "room_type",
    )

    ordering = (
        "room_number",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )