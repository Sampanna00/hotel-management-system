# ABC Hotel

[![Tests](https://github.com/Sampanna00/hotel-management-system/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/Sampanna00/hotel-management-system/actions/workflows/tests.yml)

A hotel and restaurant website built with Django: guests book rooms and
tables and order food online; staff handle everything from a dashboard.

**Live demo:** https://abc-hotel-vvni.onrender.com (the login page has one-tap
demo logins; after a quiet spell the first page can take up to a minute)

<img src="docs/screenshots/home.webp" alt="Home page: the hotel at dusk with a room search" width="100%">

## Screenshots

| Find a room | Check dates and price |
| --- | --- |
| <img src="docs/screenshots/rooms.webp" alt="Room list with a search by date, guests and type" width="100%"> | <img src="docs/screenshots/room.webp" alt="A suite with its price and availability for the chosen dates" width="100%"> |

| Menu | Staff: food orders |
| --- | --- |
| <img src="docs/screenshots/menu.webp" alt="Restaurant menu with prices and buttons to add dishes" width="100%"> | <img src="docs/screenshots/food-orders.webp" alt="Board of new, preparing and ready orders" width="100%"> |

**Staff: front desk**

<img src="docs/screenshots/front-desk.webp" alt="Guests arriving, leaving and staying today" width="100%">

**On a phone**

<p>
  <img src="docs/screenshots/phone-home.webp" alt="Home page on a phone" width="32%">
  <img src="docs/screenshots/phone-room.webp" alt="Room page on a phone" width="32%">
  <img src="docs/screenshots/phone-menu.webp" alt="Menu on a phone" width="32%">
</p>

Guests shown are made up. Photographers are listed on the site's
[photo credits](https://abc-hotel-vvni.onrender.com/photo-credits/) page.

## Features

- **Rooms:** browse rooms, check availability and book (no double bookings).
- **Restaurant:** menu, table bookings and food ordering (dine-in, takeaway,
  delivery by zone) with a cart that updates without reloading.
- **Accounts:** sign-up with email verification, log in with email or
  username, forgotten password, "My bookings" page.
- **Staff dashboard:** food orders, table bookings and the hotel front desk,
  with live counts on the tabs; add and edit dishes and rooms. Each staff role
  sees only its own area; admins see everything.
- **Emails to guests:** a receipt when they book or order, and an update when
  staff confirm, decline, cancel or move their order along.

## Technology

- Python 3.14, Django 5.2
- PostgreSQL on Supabase (Mumbai region), Supabase Storage for photos
- Django templates, plain CSS and JavaScript
- WhiteNoise and Gunicorn on the live site

## Apps

| App | What it does |
| --- | --- |
| `core` | Home page, guest emails, shared commands |
| `accounts` | Users, roles, sign-up, login, password reset |
| `hotel` | Rooms and room types |
| `reservations` | Room bookings |
| `restaurant` | Menu, cart, orders, table bookings |
| `dashboard` | Staff pages |

## Setup

1. Clone the repository and create a virtual environment:

       python -m venv .venv
       source .venv/bin/activate

2. Install dependencies:

       pip install -r requirements.txt

3. Copy `.env.example` to `.env` and fill it in (database, photo storage and
   email). Ask a teammate for the shared values privately; never commit `.env`.
4. Apply database changes, if any:

       python manage.py migrate

5. Run the development server:

       python manage.py runserver --nothreading

   `--nothreading` lets Django reuse its database connection between
   requests, which makes pages noticeably faster with a remote database.

## Tests

    python manage.py test --keepdb

Tests run against a separate test database on the same server, so they take a
few minutes. `--keepdb` reuses it between runs instead of rebuilding it.

GitHub also runs them on every push and pull request
(`.github/workflows/tests.yml`), with its own temporary database.

## Photo storage

Room and dish photos are stored in Supabase Storage, so everyone sees the same
photos. Without the `SUPABASE_*` values in `.env`, uploads are saved in the
local `media/` folder instead, and only you will see them.

One-time setup in the Supabase dashboard:

1. Storage > New bucket: name it `media` and tick **Public bucket**.
2. Storage > S3 Configuration > Access keys > New access key.
3. Put the project ref (from `https://<ref>.supabase.co`) and the two keys in
   `.env` (see `.env.example`).

Then copy any photos you have locally into the bucket:

    python manage.py upload_media

## Email

Real emails are sent one of two ways; without either, they are printed in the
terminal.

- **Brevo (used on the live site):** set `BREVO_API_KEY` (Brevo > SMTP & API >
  API keys) and `DEFAULT_FROM_EMAIL` to a sender you verified in Brevo
  (Senders, domains & dedicated IPs), e.g. `ABC Hotel <you@example.com>`.
  It sends over HTTPS, so it works on hosts that block SMTP, like Render's
  free plan.
- **SMTP (e.g. Gmail):** set `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD` (for
  Gmail, an App Password: Google Account > Security > 2-Step Verification >
  App passwords).

## Demo data

    python manage.py seed_demo          # shows what would be deleted
    python manage.py seed_demo --yes    # resets to the demo hotel

Clears every booking and order and fills in a demo hotel (rooms, menu,
tables, delivery zones, sample bookings and orders dated around today).
People who signed up keep their accounts; accounts unused for 30 days
(`--keep-days`) are deleted. Admin and staff accounts are always kept.

It also creates the demo logins `demo-guest`, `demo-frontdesk` and
`demo-kitchen`, with the password from `DEMO_PASSWORD`. Demo accounts use
`.example` addresses: they are never emailed and can't reset their
password, and sign-up refuses usernames starting with `demo-`.

With `DEMO_MODE=True` every page shows a small "demo site" notice and the
login page lists the demo logins.

**Nightly reset:** `.github/workflows/demo-reset.yml` runs
`seed_demo --yes` every night at 00:00 Nepal time. It needs the repository
secrets `DB_USER`, `DB_PASSWORD`, `DB_HOST` and `DEMO_PASSWORD`
(GitHub > Settings > Secrets and variables > Actions). Run it by hand from
the Actions tab.

## Rebranding for another hotel

Each hotel is its own deployment of this repository (with its own database
and photo storage) and its own values for the settings below. Put them in
`.env` locally, or on the Environment page on Render. Anything left out uses
the demo hotel's value. A mistyped value stops the site from starting, with a
message naming the setting. The code is in `config/branding.py`.

| Setting | Example | Notes |
| --- | --- | --- |
| `SITE_NAME` | `Everest Lodge` | Pages, emails, search results |
| `SITE_DESCRIPTION` | `A quiet lodge in...` | Search results, link previews |
| `HOTEL_SHORT_NAME` | `Everest` | Text logo; default: first word of the name |
| `HOTEL_LOGO_URL` | `https://...` | Picture logo, replaces the text one |
| `HOTEL_APP_ICON_URL` | `https://...` | 180x180 PNG for phone home screens |
| `HOTEL_COLOR_MAIN` | `"#14513F"` | Page headers, prices (white text on top) |
| `HOTEL_COLOR_ACCENT` | `"#B23A22"` | Buttons, day timetable (white text on top) |
| `HOTEL_COLOR_FOOTER` | `"#FFB938"` | Footer (dark text on top) |
| `HOTEL_COLOR_INK` | `"#14201C"` | Text |
| `HOTEL_COLOR_PAPER`, `HOTEL_COLOR_PAPER_DARK` | `"#FFFFFF"` | Background, shaded sections |
| `HOTEL_STREET`, `HOTEL_CITY` | `12 Hill Road` | |
| `HOTEL_MAP_URL` | `https://maps.app.goo.gl/...` | Default: a map search for the address |
| `HOTEL_PHONE`, `HOTEL_EMAIL` | `+977 1 234 5678` | |
| `HOTEL_INSTAGRAM_URL`, `HOTEL_FACEBOOK_URL` | `https://...` | Hidden when not set |
| `HOTEL_CURRENCY` | `NPR` | Three-letter code, for search engines |
| `HOTEL_CURRENCY_SYMBOL` | `Rs.` | Shown before prices |
| `HOTEL_CURRENCY_DECIMALS` | `0` | `2` to show cents |
| `HOTEL_CHECKIN_TIME`, `HOTEL_CHECKOUT_TIME` | `14:00` | Home page timetable, search engines |
| `HOTEL_BREAKFAST`, `HOTEL_LUNCH`, `HOTEL_DINNER` | `12:00-14:30` | `none` leaves the meal out |
| `HOTEL_TABLE_TIMES` | `12:00,13:00,18:30` | Times guests can book a table |
| `HOTEL_ROOM_COUNT`, `HOTEL_CUISINE` | `40`, `Nepali` | |
| `HOTEL_TIME_ZONE` | `Asia/Kathmandu` | |

In `.env`, keep the quotes around colours; on Render, leave them out.

Also set `DEFAULT_FROM_EMAIL` to the hotel's own sender, and leave `DEMO_MODE`
off. Still to change by hand for each hotel: the photos in `static/images/`
(and their credits in `apps/core/photo_credits.py`), and the home page wording
(the introduction and guest comments) in `apps/core/templates/core/home.html`.

The privacy and terms pages (`privacy.html` and `terms.html` in the same
folder) fill in the hotel's details by themselves, but they are a starting
point, not legal advice: each hotel should check them, above all how long it
keeps records and its cancellation rules, before going live.

## Deploying

The live site runs with `DEBUG=False`, which turns on HTTPS-only cookies and
redirects, and serves CSS/JS through WhiteNoise.

- `build.sh` installs packages, collects static files and applies migrations.
- `Procfile` / `render.yaml` start the site with Gunicorn.
- `render.yaml` is a Render Blueprint: Render > New > Blueprint > this repo,
  then fill in the values it asks for.

Settings the live site needs, on top of the ones in `.env.example`:

| Setting | Example |
| --- | --- |
| `DEBUG` | `False` |
| `ALLOWED_HOSTS` | `abc-hotel.onrender.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://abc-hotel.onrender.com` |

To try production mode locally:

    python manage.py collectstatic --no-input
    DEBUG=False SECURE_SSL_REDIRECT=False gunicorn config.wsgi --bind 127.0.0.1:8000

## Security

Never commit `.env`, database passwords or storage keys. Share them with
teammates privately.
