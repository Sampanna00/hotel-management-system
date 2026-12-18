from django import forms
from django.conf import settings

from apps.hotel.models import Room, RoomType
from apps.reservations.models import Reservation
from apps.restaurant.models import FoodCategory, MenuItem

CURRENCY = settings.HOTEL["currency_prefix"].strip()


class FoodCategoryForm(forms.ModelForm):
    class Meta:
        model = FoodCategory
        fields = ("name", "description", "is_active")
        labels = {"is_active": "Show on the menu"}
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}


class MenuItemForm(forms.ModelForm):
    class Meta:
        model = MenuItem
        fields = ("category", "name", "description", "price", "image", "is_available", "is_featured")
        labels = {
            "is_available": "Available to order",
            "is_featured": "Featured on the home page",
            "price": f"Price ({CURRENCY})",
        }
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].queryset = FoodCategory.objects.order_by("name")
        self.fields["category"].empty_label = "Pick a category"


class RoomTypeForm(forms.ModelForm):
    class Meta:
        model = RoomType
        fields = ("name", "max_occupancy", "description", "amenities", "is_active")
        labels = {"max_occupancy": "Sleeps up to", "is_active": "Bookable online"}
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "amenities": forms.Textarea(attrs={"rows": 2}),
        }


class RoomForm(forms.ModelForm):
    class Meta:
        model = Room
        fields = (
            "room_number",
            "room_type",
            "floor",
            "price_per_night",
            "status",
            "description",
            "image",
        )
        labels = {"price_per_night": f"Price per night ({CURRENCY})"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["room_type"].queryset = RoomType.objects.order_by("name")
        self.fields["room_type"].empty_label = "Pick a room type"

    def clean_status(self):
        status = self.cleaned_data["status"]
        if (
            self.instance.pk
            and status == Room.Status.MAINTENANCE
            and Reservation.objects.filter(
                room=self.instance, status=Reservation.Status.CHECKED_IN
            ).exists()
        ):
            raise forms.ValidationError(
                "A guest is checked in to this room. Check them out first."
            )
        return status
