from .models import Subject


def nav_context(request):
    theme = (
        'light'
        if request.COOKIES.get('rateeverything_theme') == 'light'
        else 'dark'
    )
    return {
        'nav_subjects': Subject.objects.filter(is_deleted=False).order_by('name'),
        'theme': theme,
    }
