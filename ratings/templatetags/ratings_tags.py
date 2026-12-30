import os
import re
from decimal import Decimal, ROUND_HALF_UP

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static

from ratings import services

register = template.Library()

_HISTORY_DECIMAL_RE = re.compile(
    r'(?<![\w.])(\d+)\.(\d{2})(?=/\d|\s*→|$)'
)


@register.filter
def percent(value):
    """Format a 0..1 fraction as a percentage without trailing zeroes."""
    if value is None:
        return '—'
    try:
        percentage = (Decimal(value) * 100).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
    except (ArithmeticError, ValueError, TypeError):
        return value
    return f'{services.format_number(percentage)}%'


@register.filter
def signed_percent(value):
    """Format a signed 0..1 difference without trailing zeroes."""
    if value is None:
        return '—'
    try:
        percentage = (Decimal(value) * 100).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
    except (ArithmeticError, ValueError, TypeError):
        return value
    if percentage == 0:
        return '0%'
    sign = '+' if percentage > 0 else '-'
    return f'{sign}{services.format_number(abs(percentage))}%'


@register.filter
def compact_number(value):
    """Format a number with at most two decimals and no trailing zeroes."""
    return services.format_number(value)


@register.filter
def compact_history_summary(value):
    """Trim rating-score zeroes in older and newer history summaries."""

    def replace(match):
        whole, fraction = match.groups()
        if fraction == '00':
            return whole
        if fraction.endswith('0'):
            return f'{whole}.{fraction[0]}'
        return f'{whole}.{fraction}'

    return _HISTORY_DECIMAL_RE.sub(replace, str(value))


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
