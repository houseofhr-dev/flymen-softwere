"""Superuser-only owner management. Every mutation runs under the workspace lock."""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from .forms import OwnerForm


def listing(actor):
    if not actor or not actor.is_active or not actor.is_superuser:
        return []
    return list(get_user_model().objects.filter(employee__isnull=True).order_by('date_joined', 'pk').values(
        'id', 'username', 'first_name', 'last_name', 'email', 'is_active', 'is_superuser'))


def protect_last_owner(user, *, active, superuser):
    if not user.pk:
        return
    others = get_user_model().objects.filter(is_active=True, employee__isnull=True).exclude(pk=user.pk)
    if not active and not others.exists():
        raise ValidationError('At least one active owner must remain.')
    if not (active and superuser) and not others.filter(is_superuser=True).exists():
        raise ValidationError('At least one active superuser must remain to manage owners.')


def mutate(action, data, actor):
    if not actor or not actor.is_active or not actor.is_superuser:
        raise PermissionDenied('Only a superuser can manage owners.')
    model = get_user_model()
    key = data.get('id')
    try:
        user = model.objects.get(pk=key) if key else model()
    except (model.DoesNotExist, ValueError, TypeError):
        raise ValidationError('This owner no longer exists.')
    if user.pk and hasattr(user, 'employee'):
        raise PermissionDenied('Manage staff logins from the Staff section.')
    if action == 'owner.delete':
        if not user.pk:
            raise ValidationError('Choose an owner to remove.')
        protect_last_owner(user, active=False, superuser=False)
        if user.pk == actor.pk:
            raise ValidationError('Use another superuser login to remove your own account.')
        username = user.username
        user.delete()
        return f'Owner removed · {username}'
    if action != 'owner.save':
        raise ValidationError('Unknown owner action.')
    original_username = user.username
    form = OwnerForm(data, instance=user)
    if not form.is_valid():
        raise ValidationError({key: list(errors) for key, errors in form.errors.items()})
    values = form.cleaned_data
    if user.pk == actor.pk:
        if values.get('new_password'):
            raise ValidationError('Use Change password to update your own password.')
        if values['username'] != original_username and not actor.check_password(values.get('current_password', '')):
            raise ValidationError('Confirm your current password to change your username.')
    active, superuser = values['access'] == 'active', values['role'] == 'superuser'
    protect_last_owner(user, active=active, superuser=superuser)
    if user.pk == actor.pk and not active:
        raise ValidationError('Use another superuser login to disable your own account.')
    user = form.save(commit=False)
    user.is_active, user.is_superuser, user.is_staff = active, superuser, True
    if values.get('new_password'):
        user.set_password(values['new_password'])
    user.save()
    actor.refresh_from_db()
    return f'Owner saved · {user.username}'
