from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.SignInView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("check-email/", views.check_email, name="check_email"),
        path("verification-status/", views.verification_status, name="verification_status"),
    path("verify/<uidb64>/<token>/", views.verify_email, name="verify_email"),
    path("resend/", views.resend_verification, name="resend_verification"),
    path("change-email/", views.change_email, name="change_email"),
    path("bookings/", views.bookings, name="bookings"),
]