from django.contrib.auth.views import (
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
)
from django.urls import path, reverse_lazy

from . import views
from .forms import NewPasswordForm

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

    # Forgot password
    path(
        "password-reset/",
        views.ResetRequestView.as_view(),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html",
        ),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            form_class=NewPasswordForm,
            success_url=reverse_lazy("accounts:password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/done/",
        PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html",
        ),
        name="password_reset_complete",
    ),
]