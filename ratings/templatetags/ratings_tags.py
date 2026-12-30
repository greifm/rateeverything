import os
from decimal import Decimal, ROUND_HALF_UP

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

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


@register.simple_tag
def versioned_static(path):
    """Add the file modification time so browsers fetch updated CSS."""
    url = static(path)
    absolute_path = finders.find(path)
    if absolute_path:
        return f'{url}?v={int(os.path.getmtime(absolute_path))}'
    return url


@register.simple_tag(takes_context=True)
def page_url(context, page_number, page_param='page', anchor=''):
    """Build a query string that changes one pagination parameter."""
    request = context.get('request')
    if request is None:
        return f'?{page_param}={page_number}{anchor}'
    params = request.GET.copy()
    params[page_param] = page_number
    return f'?{params.urlencode()}{anchor}'
