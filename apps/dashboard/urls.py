from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("restaurant/", views.restaurant, name="restaurant"),
    path("tables/", views.tables, name="tables"),
    path("hotel/", views.hotel, name="hotel"),
    path(
        "orders/<str:order_number>/status/",
        views.order_status,
        name="order_status",
    ),
    path(
        "tables/<str:booking_number>/status/",
        views.table_status,
        name="table_status",
    ),
    path(
        "reservations/<str:booking_number>/status/",
        views.reservation_status,
        name="reservation_status",
    ),

    # Managing the menu
    path("menu/", views.menu_manage, name="menu"),
    path("menu/dishes/new/", views.MenuItemCreate.as_view(), name="menu_item_add"),
    path("menu/dishes/<int:pk>/", views.MenuItemEdit.as_view(), name="menu_item_edit"),
    path("menu/dishes/<int:pk>/toggle/", views.menu_item_toggle, name="menu_item_toggle"),
    path("menu/categories/new/", views.CategoryCreate.as_view(), name="category_add"),
    path("menu/categories/<int:pk>/", views.CategoryEdit.as_view(), name="category_edit"),

    # Managing rooms
    path("rooms/", views.rooms_manage, name="rooms"),
    path("rooms/new/", views.RoomCreate.as_view(), name="room_add"),
    path("rooms/<int:pk>/", views.RoomEdit.as_view(), name="room_edit"),
    path("rooms/types/new/", views.RoomTypeCreate.as_view(), name="room_type_add"),
    path("rooms/types/<int:pk>/", views.RoomTypeEdit.as_view(), name="room_type_edit"),
]
