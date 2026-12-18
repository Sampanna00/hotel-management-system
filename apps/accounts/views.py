import time
from apps.reservations.rules import can_cancel
from apps.restaurant.rules import can_cancel_order, can_cancel_table
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, PasswordResetView
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.crypto import salted_hmac
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.views.decorators.http import require_POST

from apps.core.demo import DEMO_LOGINS

from .emails import send_verification_email
from .forms import LoginForm, RegisterForm, ResetRequestForm
from .tokens import email_verification_token

RESEND_COOLDOWN_SECONDS = 60


def _next_url(request):
    """Return a safe ?next= address, or ''."""
    nxt = request.POST.get("next") or request.GET.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(
        nxt,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return nxt
    return ""


def _cooldown_ok(request):
    """Allow one verification email per minute per browser session."""
    last = request.session.get("verify_last_sent", 0)
    return time.time() - last >= RESEND_COOLDOWN_SECONDS


def _mark_sent(request):
    request.session["verify_last_sent"] = time.time()


class SignInView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if settings.DEMO_MODE and settings.DEMO_PASSWORD:
            context["demo_logins"] = DEMO_LOGINS
            context["demo_password"] = settings.DEMO_PASSWORD
        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.request.POST.get("remember"):
            self.request.session.set_expiry(60 * 60 * 24 * 30)  # 30 days
        else:
            self.request.session.set_expiry(0)  # until the browser closes
        return response


class ResetRequestView(PasswordResetView):
    """
    Email a password reset link. Shows the same "check your inbox" page
    whether or not the address has an account, so it can't be used to
    find out who has one.
    """

    template_name = "accounts/password_reset_form.html"
    form_class = ResetRequestForm
    email_template_name = "accounts/email/password_reset.txt"
    subject_template_name = "accounts/email/password_reset_subject.txt"
    extra_email_context = {"hotel": settings.HOTEL}
    success_url = reverse_lazy("accounts:password_reset_done")

    COOLDOWN_KEY = "reset_last_sent"

    def form_valid(self, form):
        last = self.request.session.get(self.COOLDOWN_KEY, 0)
        if time.time() - last < RESEND_COOLDOWN_SECONDS:
            # Don't send again yet, but don't say so: same page as usual.
            return redirect(self.success_url)
        self.request.session[self.COOLDOWN_KEY] = time.time()
        # Remember each matching account's current password (as a
        # fingerprint), so the "check your email" page can notice when the
        # link is used on another device and move on by itself.
        email = form.cleaned_data["email"]
        self.request.session[RESET_WATCH_KEY] = {
            str(user.pk): _password_fingerprint(user) for user in form.get_users(email)
        }
        return super().form_valid(form)


RESET_WATCH_KEY = "reset_watch"


def _password_fingerprint(user):
    return salted_hmac("accounts.reset-watch", user.password).hexdigest()[:20]


def _reset_password_changed(request):
    """True once a password reset asked for in this browser has been used."""
    watch = request.session.get(RESET_WATCH_KEY) or {}
    if not watch:
        return False
    users = get_user_model().objects.filter(pk__in=watch.keys())
    return any(_password_fingerprint(user) != watch[str(user.pk)] for user in users)


def password_reset_sent(request):
    if _reset_password_changed(request):
        request.session.pop(RESET_WATCH_KEY, None)
        messages.success(request, "Your password has been changed. Log in with the new one.")
        return redirect("accounts:login")
    return render(request, "accounts/password_reset_done.html", {
        # Same page whether or not the address has an account (the watch
        # is just empty then), so it can't be used to find out who has one.
        "watching": RESET_WATCH_KEY in request.session,
    })


def password_reset_status(request):
    return JsonResponse({"changed": _reset_password_changed(request)})


def register(request):
    if request.user.is_authenticated:
        return redirect("core:home")

    form = RegisterForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        user = form.save()  # not logged in until the email is confirmed

        request.session["pending_user"] = user.pk
        request.session["pending_email"] = user.email

        if send_verification_email(request, user):
            _mark_sent(request)
        else:
            messages.error(
                request,
                "Your account was created, but we couldn't send the email. "
                "Please try 'Resend'.",
            )
        return redirect("accounts:check_email")

    return render(request, "accounts/register.html", {
        "form": form,
        "next": _next_url(request),
    })


def _pending_user_verified(request):
    email = request.session.get("pending_email")
    if not email:
        return False
    users = get_user_model().objects.filter(email__iexact=email, email_verified=True)
    # After sign-up we also know the account. After "Resend" from the
    # login page we only know the address, which is enough here.
    pk = request.session.get("pending_user")
    if pk:
        users = users.filter(pk=pk)
    return users.exists()


def check_email(request):
    email = request.session.get("pending_email")
    if not email:
        return redirect("accounts:login")
    if _pending_user_verified(request):
        request.session.pop("pending_user", None)
        request.session.pop("pending_email", None)
        messages.success(request, "Email confirmed. You can log in now.")
        return redirect("accounts:login")
    return render(request, "accounts/check_email.html", {"email": email})


def verification_status(request):
    return JsonResponse({"verified": _pending_user_verified(request)})


def verify_email(request, uidb64, token):
    User = get_user_model()
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is not None and email_verification_token.check_token(user, token):
        user.email_verified = True
        user.save(update_fields=["email_verified"])
        messages.success(request, "Email confirmed. You can log in now.")
        return redirect("accounts:login")

    return render(request, "accounts/verify_failed.html", status=400)


@require_POST
def resend_verification(request):
    User = get_user_model()
    email = (
        request.POST.get("email") or request.session.get("pending_email") or ""
    ).strip().lower()

    if not _cooldown_ok(request):
        messages.info(request, "Please wait a minute before asking for another email.")
    else:
        user = (
            User.objects.filter(email__iexact=email, email_verified=False).first()
            if email else None
        )
        if user:
            send_verification_email(request, user)
        _mark_sent(request)
        # Same message whether or not the account exists.
        messages.success(
            request,
            "If that address has an unconfirmed account, we've sent a new link.",
        )

    if email:
        previous = (request.session.get("pending_email") or "").lower()
        if email != previous:
            # The sign-up account (if any) no longer matches this address.
            # Don't store the new account's id: change_email trusts it.
            request.session.pop("pending_user", None)
        request.session["pending_email"] = email
        return redirect("accounts:check_email")
    return redirect("accounts:login")


@require_POST
def change_email(request):
    """Fix a typo in the address, for the browser session that just signed up."""
    User = get_user_model()
    pk = request.session.get("pending_user")
    user = User.objects.filter(pk=pk, email_verified=False).first() if pk else None
    if not user:
        return redirect("accounts:register")

    if not _cooldown_ok(request):
        messages.info(request, "Please wait a minute before changing the address.")
        return redirect("accounts:check_email")

    new_email = request.POST.get("email", "").strip().lower()
    try:
        validate_email(new_email)
    except ValidationError:
        messages.error(request, "That doesn't look like a valid email address.")
        return redirect("accounts:check_email")

    if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
        messages.error(request, "An account with that email already exists.")
        return redirect("accounts:check_email")

    user.email = new_email
    user.save(update_fields=["email"])
    request.session["pending_email"] = new_email

    if send_verification_email(request, user):
        _mark_sent(request)
        messages.success(request, "Updated. We've sent the link to the new address.")
    else:
        messages.error(request, "We couldn't send the email. Please try 'Resend'.")
    return redirect("accounts:check_email")


@login_required
def bookings(request):
    reservations = list(
        request.user.reservations
        .select_related("room", "room__room_type")
        .order_by("-check_in")
    )
    for r in reservations:
        r.can_cancel = can_cancel(r)

    tables = list(
        request.user.table_reservations
        .select_related("table")
        .order_by("-date", "-time")
    )
    for t in tables:
        t.can_cancel = can_cancel_table(t)

    orders = list(
        request.user.restaurant_orders
        .prefetch_related("items")
        .order_by("-created_at")[:20]
    )
    for o in orders:
        o.can_cancel = can_cancel_order(o)
        o.dish_count = sum(i.quantity for i in o.items.all())

    return render(request, "accounts/bookings.html", {
        "reservations": reservations,
        "tables": tables,
        "orders": orders,
    })