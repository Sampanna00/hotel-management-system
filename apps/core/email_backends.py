"""Send email through Brevo's web API instead of SMTP.

Some hosts (Render's free plan among them) block the SMTP ports, but
allow ordinary HTTPS, which is all this needs.
"""

import json
import logging
import urllib.error
import urllib.request
from email.utils import getaddresses, parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

API_URL = "https://api.brevo.com/v3/smtp/email"


def _contact(address):
    name, email = parseaddr(address)
    return {"name": name, "email": email} if name else {"email": email}


def _contacts(addresses):
    return [_contact(f"{n} <{e}>" if n else e) for n, e in getaddresses(addresses)]


class BrevoEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, api_key=None, timeout=None, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        self.api_key = api_key or settings.BREVO_API_KEY
        self.timeout = timeout or getattr(settings, "EMAIL_TIMEOUT", None) or 10

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            if not message.recipients():
                continue
            try:
                self._send(message)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
                logger.exception("Brevo could not send %r", message.subject)
        return sent

    def payload(self, message):
        data = {
            "sender": _contact(message.from_email),
            "subject": message.subject,
            "textContent": message.body,
        }
        for key, addresses in (("to", message.to), ("cc", message.cc), ("bcc", message.bcc)):
            if addresses:
                data[key] = _contacts(addresses)
        # Brevo needs at least one "to"; a bcc-only message goes to the sender.
        data.setdefault("to", [data["sender"]])
        if message.reply_to:
            data["replyTo"] = _contact(message.reply_to[0])
        for content, mimetype in getattr(message, "alternatives", []):
            if mimetype == "text/html":
                data["htmlContent"] = content
        return data

    def _send(self, message):
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(self.payload(message)).encode(),
            headers={
                "api-key": self.api_key,
                "accept": "application/json",
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                response.read()
        except urllib.error.HTTPError as error:
            # Brevo explains the problem (bad key, unverified sender...) in the body.
            detail = error.read().decode(errors="replace")[:500]
            raise RuntimeError(f"Brevo refused the email ({error.code}): {detail}") from error
