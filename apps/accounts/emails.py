import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from .tokens import email_verification_token

logger = logging.getLogger(__name__)


def send_verification_email(request, user):
    """Email a confirmation link. Returns True if it was handed to the mail server."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = email_verification_token.make_token(user)
    link = request.build_absolute_uri(
        reverse("accounts:verify_email", args=[uid, token])
    )
    body = render_to_string("accounts/email/verify.txt", {"user": user, "link": link, "hotel": settings.HOTEL})

    try:
        send_mail(
            f"Confirm your email - {settings.SITE_NAME}",
            body,
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
    except Exception:
        logger.exception("Could not send verification email to user %s", user.pk)
        return False
    return True