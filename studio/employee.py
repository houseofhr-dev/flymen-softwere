"""Staff-scoped reads and mutations. No company account state is serialized here."""
from decimal import Decimal
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.forms.models import model_to_dict
from django.utils import timezone
from .access import employee_for
from .forms import EventForm, StaffProfileForm
from .models import Workspace, Transaction, Event, Notice
from .preferences import for_user
from .production import OWNER_STAGES, payment_options
from .services import period, fixed, validate, mutate as owner_mutate


def member(user):
    staff = employee_for(user)
    if not staff or staff.archived or not staff.login_enabled or not user.is_active:
        raise PermissionDenied('Your staff access is unavailable. Contact an administrator.')
    return staff


def visible_orders(staff):
    return staff.assigned_orders.filter(archived=False).exclude(status__in=['draft', 'cancelled']).select_related('customer', 'current_stage').prefetch_related('stages__definition', 'files', 'assigned_staff__account', 'cutting_books', 'bills')


def snapshot(user, month=None):
    staff = member(user)
    selected = period(month).strftime('%Y-%m')
    workspace, _ = Workspace.objects.get_or_create(pk=1)
    orders = list(visible_orders(staff).order_by('due_on', 'pk'))
    order_ids = {o.pk for o in orders}
    rows = Transaction.objects.filter(Q(from_account=staff.account) | Q(to_account=staff.account)).select_related('order', 'stage').order_by('-date', '-pk')
    received = Decimal('0.00')
    transactions = []
    for row in rows:
        incoming = row.to_account_id == staff.account_id
        private_stage = row.order_reference_id or row.stage_id and row.stage.code in OWNER_STAGES
        if incoming and row.kind != 'credit' and row.affect_to and not row.void and row.date.strftime('%Y-%m') == selected:
            received += row.amount
        transactions.append({'id': row.pk, 'number': row.number, 'date': row.date, 'amount': fixed(row.amount),
            'direction': 'owed' if row.kind == 'credit' else 'received' if incoming else 'paid',
            'category': 'Order expense' if private_stage else row.category, 'reference': '' if private_stage else row.reference,
            'payment_mode': row.payment_mode, 'notes': '' if private_stage else row.notes, 'void': row.void,
            'void_reason': '' if private_stage else row.void_reason,
            'order_number': row.order.number if row.order_id in order_ids else ''})
    from .planning import rows as planning_rows
    events = planning_rows(Event, user)
    from .orders import details
    from .production import active_bill
    from .models import BillCommission
    commissions = list(BillCommission.objects.filter(staff=staff).select_related('bill__order', 'bill__order_reference'))
    return {
        'revision': workspace.revision, 'today': timezone.localdate().isoformat(), 'month': selected,
        'preferences': for_user(user),
        'profile': {'id': staff.pk, 'name': staff.account.name, 'role': staff.role,
            'phone': staff.account.phone, 'email': staff.account.email, 'username': user.username,
            'joined_on': staff.joined_on, 'salary': fixed(staff.salary)},
        'orders': [{**details(o, staff=True), 'id': o.pk, 'number': o.number, 'title': o.title, 'customer_name': o.customer.name,
                    'assigned_names': [s.account.name for s in o.assigned_staff.all()], 'quantity': o.quantity,
                    'status': 'confirmed' if o.status in OWNER_STAGES else o.status, 'placed_on': o.placed_on,
                    'due_on': o.due_on, 'notes': o.notes} for o in orders],
        'transactions': transactions, 'events': events, 'notices': planning_rows(Notice, user),
        'expense_accounts': payment_options(),
        'commissions': [{'id': c.pk, 'order': c.bill.source.number, 'product': c.product_name,
                         'date': c.bill.date, 'quantity': c.quantity, 'rate': fixed(c.rate), 'amount': fixed(c.amount),
                         'void': c.bill.void, 'actor': c.bill.created_by} for c in commissions],
        'summary': {'received': fixed(received), 'active_orders': sum(not active_bill(o) and o.status != 'delivered' for o in orders),
                    'salary': fixed(staff.salary), 'events': sum(not e['archived'] and not e['completed'] and str(e['date']).startswith(selected) for e in events)},
    }


def mutate(action, data, actor):
    staff = member(actor)
    from .production import ACTIONS, mutate as production_mutate
    if str(action).startswith(ACTIONS):
        return production_mutate(action, data, actor)
    if action == 'preferences.save':
        return owner_mutate(action, data, actor=actor)
    if action == 'staff_profile.save':
        values = validate(StaffProfileForm(data)).cleaned_data
        if values['username'] != actor.username and not actor.check_password(values.get('current_password', '')):
            raise ValidationError('Confirm your current password to change your username.')
        actor.username, actor.first_name, actor.last_name, actor.email = values['username'], values['name'], '', values['email']
        actor.full_clean(exclude=['password'])
        for field in ('name', 'phone', 'email'):
            setattr(staff.account, field, values[field])
        staff.account.full_clean()
        actor.save(update_fields=['username', 'first_name', 'last_name', 'email'])
        staff.account.save(update_fields=['name', 'phone', 'email'])
        from .audit import record
        record('account.save', {'id': staff.account_id}, actor, staff.account, 'Staff profile updated')
        return 'Profile saved'
    if str(action).startswith(('event.', 'notice.')):
        from .planning import mutate as planning_mutate
        return planning_mutate(action, data, actor)
    raise PermissionDenied('This action is not available to staff.')
