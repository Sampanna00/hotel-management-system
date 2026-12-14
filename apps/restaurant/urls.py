from django.urls import path

from . import views

app_name = "restaurant"

urlpatterns = [
    path("menu/", views.menu, name="menu"),
    path("restaurant/book/", views.book_table, name="book_table"),
    path(
        "restaurant/booking/<str:booking_number>/",
        views.table_confirmation,
        name="table_confirmation",
    ),
    path(
        "restaurant/booking/<str:booking_number>/cancel/",
        views.cancel_table,
        name="cancel_table",
    ),

    # Food ordering
    path("restaurant/cart/", views.cart_view, name="cart"),
    path("restaurant/cart/add/", views.cart_add, name="cart_add"),
    path("restaurant/cart/update/", views.cart_update, name="cart_update"),
    path("restaurant/checkout/", views.checkout, name="checkout"),
    path(
        "restaurant/order/<str:order_number>/",
        views.order_detail,
        name="order_detail",
    ),
    path(
        "restaurant/order/<str:order_number>/cancel/",
        views.cancel_order,
        name="cancel_order",
    ),
]
