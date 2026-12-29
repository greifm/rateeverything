from .models import Subject


def nav_context(request):
    return {
        'nav_subjects': Subject.objects.filter(is_deleted=False).order_by('name'),
    }
