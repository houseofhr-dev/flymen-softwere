from .models import OwnerPreference

DEFAULTS = {'theme': 'light', 'interface_size': 'small', 'accent': 'blue'}


def for_user(user):
    if user and user.is_authenticated:
        return OwnerPreference.objects.filter(user=user).values('theme', 'interface_size', 'accent').first() or dict(DEFAULTS)
    return dict(DEFAULTS)


def display_context(request):
    if request.user.is_authenticated:
        values = for_user(request.user)
    else:
        values = {
            'theme': request.COOKIES.get('flymen_theme', 'light'),
            'interface_size': request.COOKIES.get('flymen_size', 'small'),
            'accent': request.COOKIES.get('flymen_accent', 'blue'),
        }
        if values['theme'] not in ('light', 'dark'):
            values['theme'] = 'light'
        if values['interface_size'] not in ('small', 'standard', 'large'):
            values['interface_size'] = 'small'
        if values['accent'] not in dict(OwnerPreference._meta.get_field('accent').choices):
            values['accent'] = 'blue'
    return {'display_theme': values['theme'], 'display_size': values['interface_size'], 'display_accent': values['accent']}
