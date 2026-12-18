"""{{ price|money }} and {{ price|amount }}. Available in every template
without {% load %} (see TEMPLATES in settings)."""

from django import template

from apps.core import money as _money

register = template.Library()


@register.filter
def money(value):
    return _money.money(value)


@register.filter
def amount(value):
    return _money.amount(value)
