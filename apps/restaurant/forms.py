import datetime

from django import forms
from django.core.validators import RegexValidator
from django.utils import timezone

from .models import TABLE_TIME_SLOTS, TableReservation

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
            (slot.strftime("%H:%M"), slot.strftime("%H:%M"))
            for slot in TABLE_TIME_SLOTS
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
