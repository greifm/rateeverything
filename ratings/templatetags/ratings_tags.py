from decimal import Decimal, ROUND_HALF_UP

from django import template

register = template.Library()


@register.filter
def percent(value):
    """Format a 0..1 fraction as a percentage with two decimals."""
    if value is None:
        return '—'
    try:
        percentage = (Decimal(value) * 100).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
    except (ArithmeticError, ValueError, TypeError):
        return value
    return f'{percentage}%'


@register.filter
def signed_percent(value):
    """Format a signed 0..1 difference as a percentage with a sign."""
    if value is None:
        return '—'
    try:
        percentage = (Decimal(value) * 100).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
    except (ArithmeticError, ValueError, TypeError):
        return value
    return f'{percentage:+.2f}%'
