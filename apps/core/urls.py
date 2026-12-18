from django.urls import path

from . import views


app_name = "core"

urlpatterns = [
    path("", views.home, name="home"),
    path("photo-credits/", views.photo_credits, name="photo_credits"),
]