"""What makes an account part of the demo, shared by seed_demo, the login
page and the email code."""

# Demo accounts (the logins and the sample guests) all use this reserved
# domain, which can never receive mail.
DEMO_DOMAIN = "demo.abchotel.example"

# Every demo username starts with this; sign-up doesn't allow it.
DEMO_USERNAME_PREFIX = "demo-"

# The logins shown on the login page when DEMO_MODE is on: username, what it shows.
DEMO_LOGINS = [
    ("demo-guest", "Guest: bookings and orders"),
    ("demo-frontdesk", "Front desk: room bookings"),
    ("demo-kitchen", "Restaurant: orders and tables"),
]


def deliverable(email):
    """False for the reserved .example domain the demo accounts use: mail
    sent there can only bounce, which hurts the sender's reputation."""
    domain = email.rpartition("@")[2].lower().rstrip(".")
    return bool(domain) and domain != "example" and not domain.endswith(".example")


def is_demo_account(user):
    return bool(user.email) and user.email.lower().endswith("@" + DEMO_DOMAIN)
