from django.contrib import admin

from apps.accounts.admin_permissions import RoleBasedAdminMixin
from apps.accounts.models import CustomUser

from .models import (
    DeliveryZone,
    FoodCategory,
    MenuItem,
    Order,
    OrderItem,
    RestaurantTable,
    TableReservation,
)


class FoodCategoryAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = ("name", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)
    readonly_fields = ("created_at", "updated_at")


class MenuItemAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = (
        "name",
        "category",
        "price",
        "is_available",
        "is_featured",
        "created_at",
    )
    list_filter = ("category", "is_available", "is_featured")
    list_editable = ("is_featured",)
    search_fields = ("name", "description", "category__name")
    list_select_related = ("category",)
    autocomplete_fields = ("category",)
    readonly_fields = ("created_at", "updated_at")


class RestaurantTableAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = ("table_number", "capacity", "location", "status")
    list_filter = ("status", "location")
    search_fields = ("table_number", "location")
    ordering = ("table_number",)
    readonly_fields = ("created_at", "updated_at")


class DeliveryZoneAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = (
        "name",
        "delivery_fee",
        "minimum_order_amount",
        "estimated_delivery_minutes",
        "is_active",
    )
    list_filter = ("is_active",)
    search_fields = ("name", "description")
    ordering = ("name",)
    readonly_fields = ("created_at", "updated_at")


class OrderItemInline(RoleBasedAdminMixin, admin.TabularInline):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    model = OrderItem
    extra = 0

    fields = (
        "menu_item",
        "item_name",
        "quantity",
        "unit_price",
        "line_total",
    )

    readonly_fields = ("item_name", "unit_price", "line_total")
    autocomplete_fields = ("menu_item",)


class OrderAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = (
        "order_number",
        "customer",
        "fulfillment_type",
        "status",
        "payment_status",
        "total_amount",
        "created_at",
    )

    list_filter = (
        "fulfillment_type",
        "status",
        "delivery_status",
        "payment_method",
        "payment_status",
        "created_at",
    )

    search_fields = (
        "order_number",
        "customer__username",
        "customer__email",
        "recipient_name",
        "delivery_phone",
    )

    list_select_related = ("customer", "table", "delivery_zone")

    autocomplete_fields = ("table", "delivery_zone")

    readonly_fields = (
        "order_number",
        "delivery_fee",
        "total_amount",
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)
    date_hierarchy = "created_at"
    inlines = (OrderItemInline,)

    fieldsets = (
        (
            "Order Information",
            {
                "fields": (
                    "order_number",
                    "customer",
                    "fulfillment_type",
                    "status",
                    "table",
                )
            },
        ),
        (
            "Delivery Information",
            {
                "fields": (
                    "delivery_zone",
                    "recipient_name",
                    "delivery_phone",
                    "delivery_address",
                    "delivery_landmark",
                    "delivery_fee",
                    "delivery_status",
                )
            },
        ),
        (
            "Payment Information",
            {
                "fields": ("payment_method", "payment_status")
            },
        ),
        (
            "Pricing",
            {
                "fields": ("total_amount", "special_instructions")
            },
        ),
        (
            "Timestamps",
            {
                "classes": ("collapse",),
                "fields": ("created_at", "updated_at"),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))

        if obj is not None:
            readonly.extend(("fulfillment_type", "delivery_zone"))

            if request.user.role != CustomUser.Role.ADMIN:
                readonly.extend(("payment_method", "payment_status"))

        return tuple(dict.fromkeys(readonly))


admin.site.register(FoodCategory, FoodCategoryAdmin)
admin.site.register(MenuItem, MenuItemAdmin)
admin.site.register(RestaurantTable, RestaurantTableAdmin)
admin.site.register(DeliveryZone, DeliveryZoneAdmin)


class TableReservationAdmin(RoleBasedAdminMixin, admin.ModelAdmin):
    allowed_roles = (CustomUser.Role.RESTAURANT_STAFF,)

    list_display = (
        "date",
        "time",
        "name",
        "guests",
        "phone",
        "table",
        "status",
    )
    list_filter = ("status", "date")
    list_editable = ("table", "status")
    search_fields = ("booking_number", "name", "phone", "customer__email")
    list_select_related = ("table", "customer")
    date_hierarchy = "date"
    ordering = ("date", "time")
    autocomplete_fields = ("customer",)
    readonly_fields = ("booking_number", "created_at", "updated_at")


admin.site.register(TableReservation, TableReservationAdmin)
admin.site.register(Order, OrderAdmin)