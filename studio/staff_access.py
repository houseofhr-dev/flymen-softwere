from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from .access import require_admin
from .forms import StaffForm
from .models import Account, Staff


def save_staff(data, actor):
    require_admin(actor)
    from .services import record, validate
    key = data.get('id')
    item = record(Staff, key) if key else Staff()
    if item.archived:
        raise ValidationError('Restore this staff member from the recycle bin first.')
    values = validate(StaffForm(data)).cleaned_data
    account = item.account if key else Account(kind='staff')
    for field in ('name', 'phone', 'email'):
        setattr(account, field, values[field])
    account.full_clean()
    username = values.get('username') or (item.user.username if item.user_id else '')
    password = values.get('new_password', '')
    if password != values.get('password_confirm', ''):
        raise ValidationError('Passwords do not match.')
    if not key and (not username or not password):
        raise ValidationError('Set a username and password for the new staff member.')
    if username or password:
        user = item.user if item.user_id else get_user_model()()
        if not user.pk and not password:
            raise ValidationError('Set a password to enable this staff login.')
        if not username:
            raise ValidationError('Enter a username.')
        user.username, user.first_name, user.last_name, user.email = username, values['name'], '', values['email']
        user.is_superuser = user.is_staff = False
        if password:
            validate_password(password, user)
            user.set_password(password)
        item.login_enabled = values.get('access', '') != 'disabled'
        user.is_active = item.login_enabled
        user.full_clean(exclude=['password'])
        user.save()
        item.user = user
    account.save()
    item.account = account
    for field in ('role', 'joined_on', 'salary', 'notes'):
        setattr(item, field, values[field])
    item.full_clean()
    item.save()
    return f'Staff member saved · {account.name}'
