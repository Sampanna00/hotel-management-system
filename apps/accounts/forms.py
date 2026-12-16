from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.core.exceptions import ValidationError

from apps.core.demo import DEMO_USERNAME_PREFIX, deliverable

from .models import CustomUser


class LoginForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "That email/username and password don't match. Please try again.",
        "inactive": "This account is inactive.",
    }

    # Set when the password was right but the email isn't confirmed yet.
    unverified_email = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email or username"
        self.fields["username"].widget.attrs.update({
            "placeholder": "Email or username",
            "autocomplete": "username",
        })
        self.fields["password"].widget.attrs.update({
            "placeholder": "Password",
            "autocomplete": "current-password",
        })

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        # Only reached when the password was correct, so this doesn't reveal
        # anything to someone guessing passwords.
        if not user.email_verified:
            self.unverified_email = user.email
            raise ValidationError(
                "Please confirm your email address first. "
                "We sent you a link when you signed up.",
                code="unverified",
            )


class RegisterForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = CustomUser
        fields = ("username", "first_name", "last_name", "email", "phone_number")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        self.fields["last_name"].required = True
        self.fields["email"].required = True
        self.fields["phone_number"].label = "Phone (optional)"

        placeholders = {
            "first_name": ("First name", "given-name"),
            "last_name": ("Last name", "family-name"),
            "email": ("Email address", "email"),
            "phone_number": ("Phone (optional)", "tel"),
            "username": ("Username", "username"),
            "password1": ("Password", "new-password"),
            "password2": ("Confirm password", "new-password"),
        }
        for name, (text, auto) in placeholders.items():
            self.fields[name].widget.attrs.update({
                "placeholder": text,
                "autocomplete": auto,
            })

    def clean_username(self):
        username = self.cleaned_data.get("username", "")
        # An "@" in a username could collide with someone's email at login.
        if "@" in username:
            raise ValidationError("Usernames can't contain the @ symbol.")
        # Kept for the demo accounts, which the nightly reset recreates.
        if username.lower().startswith(DEMO_USERNAME_PREFIX):
            raise ValidationError("Please pick a username that doesn't start with \"demo-\".")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if not deliverable(email):
            raise ValidationError("Please use an email address that can receive mail.")
        if CustomUser.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        # Never trust the browser for these.
        user.role = CustomUser.Role.CUSTOMER
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class ResetRequestForm(PasswordResetForm):
    """Ask for the email address to send a reset link to."""

    def get_users(self, email):
        # Demo accounts can't reset their password (and their address can't
        # receive mail anyway); the page looks the same either way.
        return (user for user in super().get_users(email) if deliverable(user.email))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].label = "Email address"
        self.fields["email"].widget.attrs.update({
            "placeholder": "Email address",
            "autocomplete": "email",
        })


class NewPasswordForm(SetPasswordForm):
    """Choose a new password from the emailed link."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        placeholders = {
            "new_password1": "New password",
            "new_password2": "Confirm new password",
        }
        for name, text in placeholders.items():
            self.fields[name].widget.attrs.update({
                "placeholder": text,
                "autocomplete": "new-password",
            })

    def save(self, commit=True):
        user = super().save(commit=False)
        # The link reached their inbox, so the address is confirmed too.
        # Otherwise an unconfirmed user would reset and still be locked out.
        user.email_verified = True
        if commit:
            user.save()
        return user
