from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("restaurant/", views.restaurant, name="restaurant"),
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
]
