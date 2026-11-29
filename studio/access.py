from functools import wraps
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from .models import Staff


def employee_for(user):
    if not user or not user.is_authenticated:
        return None
    return Staff.objects.select_related('account', 'user').filter(user=user).first()


def require_admin(user):
    if not user or not user.is_active or not user.is_superuser or employee_for(user):
        raise PermissionDenied('Only a superuser can manage staff access.')


def owners_only(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if employee_for(request.user):
            return JsonResponse({'error': 'This section is available to owners only.'}, status=403)
        return view(request, *args, **kwargs)
    return wrapped
