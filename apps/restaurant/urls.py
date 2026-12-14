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
]
