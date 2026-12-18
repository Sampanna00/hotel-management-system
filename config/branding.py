"""
Everything that makes the site one particular hotel's: name, logo, colours,
contact details, currency and opening times.

Each value comes from an environment variable (.env locally, the Environment
page on Render), so a new hotel is a new deployment with its own values and
no code changes. Unset or empty variables use the demo hotel's values below.
The README lists them all.

Templates get this as {{ hotel.phone }} etc.; Python uses settings.HOTEL.
"""

import datetime
import re
from urllib.parse import quote_plus

from django.core.exceptions import ImproperlyConfigured

# Variable -> (CSS variable, demo colour). The same colours are the defaults
# in static/css/site.css.
COLOURS = {
    "HOTEL_COLOR_MAIN": ("green", "#14513F"),         # page headers, prices
    "HOTEL_COLOR_ACCENT": ("brick", "#B23A22"),       # buttons, day timetable
    "HOTEL_COLOR_FOOTER": ("lamp", "#FFB938"),        # footer
    "HOTEL_COLOR_INK": ("ink", "#14201C"),            # text
    "HOTEL_COLOR_PAPER": ("paper", "#FFFFFF"),        # page background
    "HOTEL_COLOR_PAPER_DARK": ("paper-2", "#E3ECE5"),  # shaded sections
}


def _rgb(hex_colour):
    return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))


def _colours(get):
    """
    All colours by CSS name, and the CSS that applies the changed ones.
    Values are checked to be #RRGGBB, so they are safe inside <style>.
    """
    colours, css = {}, []
    for variable, (name, default) in COLOURS.items():
        value = get(variable, default)
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ImproperlyConfigured(f'{variable} must look like "#B23A22", not "{value}".')
        colours[name.replace("-", "_")] = value
        if value.upper() == default:
            continue
        rgb = _rgb(value)
        css.append(f"--{name}:{value}")
        css.append(f"--{name}-rgb:{','.join(map(str, rgb))}")
    return colours, f":root{{{';'.join(css)}}}" if css else ""


def _time(variable, text):
    try:
        return datetime.datetime.strptime(text.strip(), "%H:%M").time()
    except ValueError:
        raise ImproperlyConfigured(
            f'{variable}: "{text.strip()}" is not a time like 18:30.'
        ) from None


def _meals(get):
    """Meals with their opening times; "none" leaves a meal out."""
    meals = []
    for name, default in (
        ("Breakfast", "07:00-10:30"), ("Lunch", "12:00-14:30"), ("Dinner", "18:30-22:30"),
    ):
        variable = f"HOTEL_{name.upper()}"
        value = get(variable, default)
        if value.lower() == "none":
            continue
        start, dash, end = value.partition("-")
        if not dash:
            raise ImproperlyConfigured(f'{variable} must look like "{default}", not "{value}".')
        meals.append({
            "name": name,
            "opens": f"{_time(variable, start):%H:%M}",
            "closes": f"{_time(variable, end):%H:%M}",
        })
    return meals


def _day(meals, table_times, checkin, checkout):
    """The home page's "A day at the hotel" timetable, in time order."""
    rows = [
        {"time": checkout, "title": "Check-out", "text": "Hand your key in at reception."},
        {"time": checkin, "title": "Check-in", "text": "Rooms are ready from now on."},
    ]
    for meal in meals:
        text = {
            "Breakfast": f"Served until {meal['closes']}.",
            "Lunch": f"The kitchen serves until {meal['closes']}.",
            "Dinner": f"Kitchen closes at {meal['closes']}.",
        }[meal["name"]]
        last_table = max(table_times)
        if meal["name"] == "Dinner" and last_table >= meal["opens"]:
            text = f"Last tables at {last_table}, kitchen closes at {meal['closes']}."
        rows.append({"time": meal["opens"], "title": meal["name"], "text": text})
    return sorted(rows, key=lambda row: row["time"])


def _url(get, variable):
    value = get(variable, "")
    if value and not value.startswith(("https://", "http://")):
        raise ImproperlyConfigured(f"{variable} must be a full address starting with https://")
    return value


def load_hotel(env):
    """The hotel's details from a mapping of environment variables."""

    def get(variable, default):
        return (env.get(variable) or "").strip() or default

    name = get("SITE_NAME", "ABC Hotel")
    # Text logo: the short name large, the rest of the name small beside it.
    short_name = get("HOTEL_SHORT_NAME", name.split()[0])
    rest = name[len(short_name):].strip() if name.startswith(short_name) else ""

    street = get("HOTEL_STREET", "00 Street Name")
    city = get("HOTEL_CITY", "Your City")
    phone = get("HOTEL_PHONE", "+00 000 000 000")
    email = get("HOTEL_EMAIL", "stay@abchotel.example")

    # "Rs." and "NPR" read better with a space before the number, "$" without.
    symbol = get("HOTEL_CURRENCY_SYMBOL", "Rs.")
    decimals = get("HOTEL_CURRENCY_DECIMALS", "0")
    if decimals not in ("0", "2"):
        raise ImproperlyConfigured("HOTEL_CURRENCY_DECIMALS must be 0 or 2.")

    # Seating times offered when booking a table.
    table_times = [
        f"{_time('HOTEL_TABLE_TIMES', time):%H:%M}"
        for time in get("HOTEL_TABLE_TIMES", "12:00,13:00,14:00,18:30,19:30,20:30,21:30").split(",")
    ]
    checkin = f"{_time('HOTEL_CHECKIN_TIME', get('HOTEL_CHECKIN_TIME', '14:00')):%H:%M}"
    checkout = f"{_time('HOTEL_CHECKOUT_TIME', get('HOTEL_CHECKOUT_TIME', '11:00')):%H:%M}"
    colours, colour_css = _colours(get)
    meals = _meals(get)

    # Only real details go to search engines, never the placeholders above.
    schema = {}
    if get("HOTEL_PHONE", ""):
        schema["telephone"] = phone
    if get("HOTEL_EMAIL", ""):
        schema["email"] = email
    if get("HOTEL_STREET", "") and get("HOTEL_CITY", ""):
        schema["address"] = {
            "@type": "PostalAddress", "streetAddress": street, "addressLocality": city,
        }

    return {
        "name": name,
        "short_name": short_name,
        "name_rest": rest,
        "initial": short_name[0].upper(),
        "description": get(
            "SITE_DESCRIPTION",
            "A small hotel with a Nepali kitchen: book a room, "
            "order food or reserve a table online.",
        ),
        "logo_url": _url(get, "HOTEL_LOGO_URL"),
        "app_icon_url": _url(get, "HOTEL_APP_ICON_URL"),
        "colours": colours,
        "colour_css": colour_css,
        "street": street,
        "city": city,
        "map_url": _url(get, "HOTEL_MAP_URL") or (
            f"https://www.google.com/maps/search/?api=1&query={quote_plus(f'{name}, {street}, {city}')}"
            if "address" in schema else "https://maps.google.com"
        ),
        "phone": phone,
        "phone_link": re.sub(r"[^0-9+]", "", phone),
        "email": email,
        "instagram_url": _url(get, "HOTEL_INSTAGRAM_URL"),
        "facebook_url": _url(get, "HOTEL_FACEBOOK_URL"),
        "room_count": get("HOTEL_ROOM_COUNT", "40"),
        "cuisine": get("HOTEL_CUISINE", "Nepali"),
        "currency": get("HOTEL_CURRENCY", "NPR").upper(),
        "currency_prefix": symbol + (" " if symbol[-1].isalpha() or symbol[-1] == "." else ""),
        "currency_decimals": int(decimals),
        "checkin_time": checkin,
        "checkout_time": checkout,
        "day": _day(meals, table_times, checkin, checkout),
        "meals": meals,
        "kitchen_closes": meals[-1]["closes"] if meals else "",
        "table_times": table_times,
        "schema": schema,
    }
