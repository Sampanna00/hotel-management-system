from django.urls import path

from . import views

app_name = "reservations"

urlpatterns = [
    path("book/<int:room_id>/", views.book, name="book"),
    path("confirmation/<str:booking_number>/", views.confirmation, name="confirmation"),
    path("cancel/<str:booking_number>/", views.cancel, name="cancel"),
]