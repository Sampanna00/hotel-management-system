from django import forms
from django.utils import timezone

from .models import Reservation


class BookingForm(forms.Form):
    MAX_NIGHTS = 30

    check_in = forms.DateField(
        widget=forms.DateInput(
            attrs={"type": "date", "data-checkin": ""}, format="%Y-%m-%d"
        )
    )
    check_out = forms.DateField(
        widget=forms.DateInput(
            attrs={"type": "date", "data-checkout": ""}, format="%Y-%m-%d"
        )
    )
    guests = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={"min": 1, "inputmode": "numeric"}),
    )
    special_requests = forms.CharField(
        required=False,
        max_length=500,
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Late arrival, an extra bed, a quiet room...",
        }),
    )

    def __init__(self, *args, room, **kwargs):
        self.room = room
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        check_in = cleaned.get("check_in")
        check_out = cleaned.get("check_out")
        guests = cleaned.get("guests")

        today = timezone.localdate()
        dates_ok = bool(check_in and check_out)

        if check_in and check_in < today:
            self.add_error("check_in", "Check-in can't be in the past.")
            dates_ok = False

        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out", "Check-out must be after check-in.")
            dates_ok = False

        if dates_ok:
            nights = (check_out - check_in).days
            if nights > self.MAX_NIGHTS:
                self.add_error(
                    "check_out",
                    f"Stays are limited to {self.MAX_NIGHTS} nights online. "
                    "Please contact us for longer stays.",
                )
            elif Reservation.objects.filter(
                room=self.room,
                status__in=Reservation.ACTIVE_STATUSES,
                check_in__lt=check_out,
                check_out__gt=check_in,
            ).exists():
                self.add_error(
                    None,
                    "Sorry, this room is already booked for those dates. "
                    "Please choose different dates or another room.",
                )

        max_guests = self.room.room_type.max_occupancy
        if guests and guests > max_guests:
            self.add_error("guests", f"This room sleeps {max_guests} at most.")

        return cleaned