import datetime

from django import forms
from django.conf import settings
from django.core.validators import RegexValidator
from django.utils import timezone

from apps.core.money import money

from .models import (
    DeliveryZone,
    Order,
    RestaurantTable,
    TableReservation,
)

MAX_DAYS_AHEAD = 60

phone_validator = RegexValidator(
    r"^\+?[0-9][0-9 \-]{5,18}[0-9]$",
    "Enter a phone number using digits, spaces or dashes.",
)


def _parse_slot(value):
    return datetime.datetime.strptime(value, "%H:%M").time()


class TableReservationForm(forms.Form):
    """
    The "hold my table" form. Field names match the homepage form.
    """

    name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    phone = forms.CharField(
        max_length=30,
        validators=[phone_validator],
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    time = forms.TypedChoiceField(
        choices=[("", "Pick")] + [
            (slot, slot) for slot in settings.HOTEL["table_times"]
        ],
        coerce=_parse_slot,
    )
    guests = forms.IntegerField(
        min_value=1,
        max_value=TableReservation.MAX_GUESTS,
        widget=forms.NumberInput(attrs={"inputmode": "numeric"}),
    )
    notes = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={
            "rows": 2,
            "placeholder": "Allergies, a birthday, a high chair",
        }),
    )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if not name:
            raise forms.ValidationError("Please tell us your name.")
        return name

    def clean_date(self):
        date = self.cleaned_data["date"]
        today = timezone.localdate()
        if date < today:
            raise forms.ValidationError("That date has already passed.")
        if date > today + datetime.timedelta(days=MAX_DAYS_AHEAD):
            raise forms.ValidationError(
                f"We take bookings up to {MAX_DAYS_AHEAD} days ahead."
            )
        return date

    def clean(self):
        cleaned = super().clean()
        date = cleaned.get("date")
        time = cleaned.get("time")
        if date and time:
            starts = timezone.make_aware(datetime.datetime.combine(date, time))
            if starts <= timezone.now():
                self.add_error("time", "That time has already passed today.")
        return cleaned

    # ── Keeping a logged-out guest's details while they log in ──

    def to_session(self):
        data = self.cleaned_data
        return {
            "name": data["name"],
            "phone": data["phone"],
            "date": data["date"].isoformat(),
            "time": data["time"].strftime("%H:%M"),
            "guests": data["guests"],
            "notes": data["notes"],
        }


# ============================================================
# FOOD ORDER CHECKOUT
# ============================================================

class TableChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, table):
        label = f"Table {table.table_number}"
        if table.location:
            label += f" · {table.location}"
        return label


class ZoneChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, zone):
        label = f"{zone.name} · {money(zone.delivery_fee)} delivery"
        if zone.minimum_order_amount:
            label += f" · min. order {money(zone.minimum_order_amount)}"
        return label + f" · about {zone.estimated_delivery_minutes} min"


class CheckoutForm(forms.Form):
    """
    How the guest wants their food. Only the fields for the chosen
    option are kept; the rest are cleared before the order is made.
    """

    DELIVERY_FIELDS = (
        "delivery_zone",
        "recipient_name",
        "delivery_phone",
        "delivery_address",
        "delivery_landmark",
    )

    fulfillment_type = forms.ChoiceField(
        widget=forms.RadioSelect,
        label="How would you like it?",
    )
    table = TableChoiceField(
        queryset=RestaurantTable.objects.none(),
        required=False,
        empty_label="Pick your table",
        label="Your table",
    )
    delivery_zone = ZoneChoiceField(
        queryset=DeliveryZone.objects.none(),
        required=False,
        empty_label="Pick your area",
        label="Delivery area",
    )
    recipient_name = forms.CharField(
        max_length=150,
        required=False,
        label="Name",
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    delivery_phone = forms.CharField(
        max_length=30,
        required=False,
        validators=[phone_validator],
        label="Phone",
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    delivery_address = forms.CharField(
        max_length=300,
        required=False,
        label="Address",
        widget=forms.Textarea(attrs={"rows": 2, "autocomplete": "street-address"}),
    )
    delivery_landmark = forms.CharField(
        max_length=255,
        required=False,
        label="Landmark (optional)",
        widget=forms.TextInput(attrs={"placeholder": "Near the temple, blue gate"}),
    )
    special_instructions = forms.CharField(
        max_length=500,
        required=False,
        label="Anything the kitchen should know",
        widget=forms.Textarea(attrs={"rows": 2, "placeholder": "Less spicy, no onions"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        tables = (
            RestaurantTable.objects
            .exclude(status=RestaurantTable.Status.MAINTENANCE)
            .order_by("table_number")
        )
        zones = DeliveryZone.objects.filter(is_active=True).order_by("name")
        self.fields["table"].queryset = tables
        self.fields["delivery_zone"].queryset = zones

        # Offer only what the restaurant has set up.
        labels = {
            Order.FulfillmentType.DINE_IN: "Dine in, I'm at a table",
            Order.FulfillmentType.TAKEAWAY: "Takeaway, I'll pick it up",
            Order.FulfillmentType.DELIVERY: "Delivery to my address",
        }
        choices = []
        for value in Order.FulfillmentType.values:
            if value == Order.FulfillmentType.DINE_IN and not tables.exists():
                continue
            if value == Order.FulfillmentType.DELIVERY and not zones.exists():
                continue
            choices.append((value, labels[value]))
        self.fields["fulfillment_type"].choices = choices

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("fulfillment_type")

        for name in ("recipient_name", "delivery_phone", "delivery_address", "delivery_landmark"):
            cleaned[name] = (cleaned.get(name) or "").strip()

        if kind == Order.FulfillmentType.DINE_IN:
            if not cleaned.get("table"):
                self.add_error("table", "Please pick the table you're sitting at.")
        else:
            cleaned["table"] = None
            self.errors.pop("table", None)

        if kind == Order.FulfillmentType.DELIVERY:
            required = {
                "delivery_zone": "Please pick your area.",
                "recipient_name": "Who should we deliver to?",
                "delivery_phone": "We need a phone number for the rider.",
                "delivery_address": "Please enter the delivery address.",
            }
            for name, message in required.items():
                if not cleaned.get(name) and name not in self.errors:
                    self.add_error(name, message)
        else:
            cleaned["delivery_zone"] = None
            for name in self.DELIVERY_FIELDS[1:]:
                cleaned[name] = ""
            # Errors in hidden delivery fields shouldn't block the order.
            for name in self.DELIVERY_FIELDS:
                self.errors.pop(name, None)

        return cleaned
