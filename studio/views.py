import csv
import hashlib
import json
from uuid import UUID
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm
from django.core import serializers
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from .models import Workspace, Account, Staff, Order, Transaction, Event, Activity, MutationReceipt, Notice, AccountCategory, OpeningEntry, RecordChange, StageDefinition, OrderStage, OrderFile
from .services import mutate, snapshot, period
from .access import employee_for, owners_only


@require_GET
def health(request):
    # A lightweight probe: no records, credentials, or infrastructure details.
    from django.db import connection, DatabaseError
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        response = JsonResponse({'status': 'ok'})
    except DatabaseError:
        response = JsonResponse({'status': 'unavailable'}, status=503)
    response['Cache-Control'] = 'no-store'
    return response


def setup(request):
    if get_user_model().objects.exists() or not settings.ALLOW_SETUP:
        return redirect('login')
    form = UserCreationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            Workspace.objects.get_or_create(pk=1)
            Workspace.objects.filter(pk=1).update(revision=F('revision') + 1)
            if get_user_model().objects.exists():
                return redirect('login')
            user = form.save()
            user.is_staff = user.is_superuser = True
            user.save(update_fields=['is_staff', 'is_superuser'])
            Account.objects.get_or_create(name='Business bank', defaults={'kind': 'company'})
            Account.objects.get_or_create(name='Cash in hand', defaults={'kind': 'company'})
            Activity.objects.create(description='Flymen workspace created', actor=user.username)
        login(request, user)
        return redirect('workspace')
    return render(request, 'studio/auth.html', {'form': form, 'setup': True})


def sign_in(request):
    if request.user.is_authenticated:
        return redirect('workspace')
    if not get_user_model().objects.exists() and settings.ALLOW_SETUP:
        return redirect('setup')
    form = AuthenticationForm(request, data=request.POST or None)
    if request.method == 'POST' and form.is_valid():
        login(request, form.get_user())
        return redirect('workspace')
    return render(request, 'studio/auth.html', {'form': form})


@login_required
@ensure_csrf_cookie
def workspace(request):
    return render(request, 'studio/workspace.html', {'today': timezone.localdate().isoformat(), 'staff_portal': bool(employee_for(request.user))})


@login_required
def password(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save(commit=False)
        user.save(update_fields=['password'])
        update_session_auth_hash(request, user)
        messages.success(request, 'Your password has been updated.')
        return redirect('/#profile')
    return render(request, 'studio/auth.html', {'form': form, 'password_change': True})


def api_auth(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Please sign in again.'}, status=401)
        staff = employee_for(request.user)
        if staff and (staff.archived or not staff.login_enabled):
            return JsonResponse({'error': 'Staff access is disabled. Contact an administrator.'}, status=403)
        return view(request, *args, **kwargs)
    return wrapped


@require_GET
@api_auth
@owners_only
def state(request):
    try:
        with transaction.atomic():
            return JsonResponse(snapshot(request.GET.get('month'), user=request.user))
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)


@require_POST
@api_auth
@owners_only
def action(request):
    return execute_action(request)


@require_GET
@api_auth
def staff_state(request):
    from . import employee
    try:
        with transaction.atomic():
            return JsonResponse(employee.snapshot(request.user, request.GET.get('month')))
    except PermissionDenied as exc:
        return JsonResponse({'error': str(exc)}, status=403)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)


@require_POST
@api_auth
def staff_action(request):
    if not employee_for(request.user):
        return JsonResponse({'error': 'A staff login is required.'}, status=403)
    return execute_action(request, staff_mode=True)


def execute_action(request, staff_mode=False):
    from . import employee
    build_state = (lambda month: employee.snapshot(request.user, month)) if staff_mode else (lambda month: snapshot(month, user=request.user))
    try:
        body = json.loads(request.body)
        if not isinstance(body, dict) or not isinstance(body.get('data'), dict):
            raise ValidationError('Send a valid action and data object.')
        action_name, data = body.get('action'), body['data']
        month = period(body.get('month')).strftime('%Y-%m')
        key = UUID(body['request_id'])
        # Password confirmation is checked but never persisted in retry receipts.
        digest_data = {key: value for key, value in data.items() if key not in ('current_password', 'new_password', 'password_confirm')}
        digest = hashlib.sha256(json.dumps([request.user.pk, action_name, digest_data], sort_keys=True).encode()).hexdigest()
        with transaction.atomic():
            existing = MutationReceipt.objects.filter(key=key).first()
            if existing:
                if existing.digest != digest:
                    raise ValidationError('This request was already used. Reopen the form to make another change.')
                return JsonResponse({'message': 'Already saved', 'state': build_state(month)})
            revision = body.get('revision')
            if type(revision) is not int or not Workspace.objects.filter(pk=1, revision=revision).update(revision=F('revision') + 1, updated_at=timezone.now()):
                return JsonResponse({'error': 'The workspace changed in another tab. Refresh before trying again.', 'conflict': True}, status=409)
            from . import audit
            previous = audit.before(action_name, data)
            message = employee.mutate(action_name, data, request.user) if staff_mode else mutate(action_name, data, actor=request.user)
            private = audit.record(action_name, data, request.user, previous, message)
            if not private and action_name not in ('activity.delete', 'activity.clear', 'preferences.save', 'staff_profile.save'):
                Activity.objects.create(description=message[:300], actor=request.user.username)
            MutationReceipt.objects.create(key=key, digest=digest)
            result = build_state(month)
        response = JsonResponse({'message': message, 'state': result})
        if action_name == 'preferences.save':
            for key, value in (('flymen_theme', result['preferences']['theme']), ('flymen_size', result['preferences']['interface_size']), ('flymen_accent', result['preferences']['accent'])):
                response.set_cookie(key, value, max_age=31536000, httponly=True, samesite='Lax', secure=not settings.DEBUG)
        return response
    except PermissionDenied as exc:
        return JsonResponse({'error': str(exc)}, status=403)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages), 'fields': getattr(exc, 'message_dict', {})}, status=400)
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return JsonResponse({'error': 'Invalid request. Check the form and try again.'}, status=400)
    except IntegrityError:
        return JsonResponse({'error': 'This change conflicts with an existing record. Use a unique name and refresh.'}, status=400)


def safe_csv(value):
    value = str(value)
    return "'" + value if value.startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else value


@login_required
@require_GET
@owners_only
def export_transactions(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="flymen-transactions.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['Number', 'Date', 'Type', 'From', 'To', 'Amount (INR)', 'Category', 'Order', 'Reference', 'Status', 'Notes'])
    for row in Transaction.objects.select_related('from_account', 'to_account', 'order', 'order_reference'):
        writer.writerow([safe_csv(v) for v in [row.number, row.date, row.kind, row.from_account.name if row.from_account_id else '',
            row.to_account.name, row.amount, row.category, row.order.number if row.order else row.order_reference.number if row.order_reference_id else '', row.reference,
            'Reversed' if row.void else 'Posted', row.notes]])
    from .accounts import opening_rows
    for row in opening_rows(Account.objects.prefetch_related('opening_entries')):
        writer.writerow([safe_csv(v) for v in ['OB-' + row['id'], row['date'], 'Opening balance / non-cash', row['account_name'], '', row['amount'], 'Opening balance', '', '', 'Non-cash', row['description'] + ' · ' + row['actor']]])
    for row in snapshot(user=request.user)['journal_entries']:
        writer.writerow([safe_csv(v) for v in [row['number'], row['date'], row['kind'] + ' / non-cash', row['from_name'], row['to_name'], row['amount'], row['category'], row['order_number'], '', 'Reversed' if row['void'] else 'Non-cash', row['void_reason'] or row['actor']]])
    return response


@require_GET
@api_auth
def export_calendar(request):
    from .calendar_export import calendar_context, render_calendar_pdf

    try:
        with transaction.atomic():
            context = calendar_context(request.GET.get('month'), user=request.user, selected_scope=request.GET.get('scope'))
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    response = HttpResponse(render_calendar_pdf(context), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="flymen-{context["scope"].lower()}-calendar-{context["period"]}.pdf"'
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
@api_auth
def export_staff(request):
    from .staff_export import export_rows, render_staff_pdf
    try:
        with transaction.atomic():
            rows = export_rows(request.user, request.GET)
    except PermissionDenied as exc:
        return JsonResponse({'error': str(exc)}, status=403)
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    if request.GET.get('format') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        writer = csv.writer(response)
        detail = bool(rows and 'assignments' in rows[0])
        writer.writerow(['Name', 'Role', 'Phone', 'Email', 'Joined', 'Monthly salary (INR)', 'Username', 'Access']
                        + (['Month', 'Paid (INR)', 'Assigned orders'] if detail else []))
        for row in rows:
            values = [row[key] for key in ('name', 'role', 'phone', 'email', 'joined_on', 'salary', 'username', 'access')]
            if detail:
                values.extend([row['month'], row['paid'], ', '.join(o['number'] for o in row['assignments'])])
            writer.writerow([safe_csv(v) for v in values])
        filename = 'flymen-staff.csv'
    else:
        response = HttpResponse(render_staff_pdf(rows), content_type='application/pdf')
        filename = 'flymen-staff.pdf'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required
@require_GET
@owners_only
def backup(request):
    from .models import CuttingBook, QuantityChange, OrderReference, OrderBill, BillCommission, FabricColor, FabricPhoto, TransactionTag, TransactionRevision, DaybookHidden, BillAdjustment
    with transaction.atomic():
        records = []
        for model in (Workspace, AccountCategory, Account, OpeningEntry, Staff, StageDefinition, Order, OrderStage, OrderFile, FabricColor, FabricPhoto, CuttingBook, QuantityChange, OrderReference, OrderBill, BillCommission, TransactionTag, Transaction, TransactionRevision, DaybookHidden, BillAdjustment, Event, Notice, RecordChange, Activity):
            records.extend(model.objects.filter(owner__isnull=True) if model in (Event, Notice, RecordChange) else model.objects.all())
        data = json.loads(serializers.serialize('json', records))
        for record in data:
            if record['model'] == 'studio.staff':
                record['fields']['user'] = None
            if record['model'] in ('studio.event', 'studio.notice'):
                record['fields']['author'] = None
        content = json.dumps(data, indent=2)
    response = HttpResponse(content, content_type='application/json')
    response['Content-Disposition'] = f'attachment; filename="flymen-backup-{timezone.localdate()}.json"'
    return response


@require_GET
@api_auth
def export_notices(request):
    from .planning import scope, rows
    from .notice_export import render_notices_pdf
    try:
        selected = scope(request.GET.get('scope'))
    except ValidationError as exc:
        return JsonResponse({'error': ' '.join(exc.messages)}, status=400)
    with transaction.atomic():
        notices = [r for r in rows(Notice, request.user) if not r['archived'] and r['scope'] == selected]
    if request.GET.get('format') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(['Title', 'Note', 'Scope', 'Created by', 'Updated by', 'Updated at'])
        for row in notices:
            writer.writerow([safe_csv(row[key] or '') for key in ('title', 'body', 'scope', 'created_by', 'updated_by', 'updated_at')])
        suffix = 'csv'
    else:
        response = HttpResponse(render_notices_pdf(notices, selected), content_type='application/pdf')
        suffix = 'pdf'
    response['Content-Disposition'] = f'attachment; filename="flymen-{selected}-noticeboard.{suffix}"'
    response['Cache-Control'] = 'private, no-store'
    return response


@require_GET
@api_auth
@owners_only
def export_accounts(request):
    from .account_export import export_data, render_pdf
    try:
        with transaction.atomic():
            context = export_data(request.user, request.GET)
    except ValidationError as error:
        return JsonResponse({'error': ' '.join(error.messages)}, status=400)
    if request.GET.get('format') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response.write('\ufeff')
        writer = csv.writer(response)
        headers = ['Account', 'Type', 'Phone', 'Email', 'Address', 'Opening balance', 'Opening description', 'Current balance', 'Notes']
        writer.writerow(headers + (['Date', 'Particulars', 'Receipt', 'Payment', 'Running balance', 'By', 'Status'] if context['detail'] else []))
        for a in context['rows']:
            values = [a[k] for k in ('name', 'type_name', 'phone', 'email', 'full_address', 'opening_balance', 'opening_description', 'balance', 'notes')]
            if context['detail']:
                for r in a['ledger']:
                    writer.writerow([safe_csv(v) for v in values + [r['date'], r['description'], r['receipt'], r['payment'], r['balance'], r['actor'], 'Reversed' if r['void'] else r['kind']]])
                if not a['ledger']:
                    writer.writerow([safe_csv(v) for v in values] + [''] * 7)
            else:
                writer.writerow([safe_csv(v) for v in values])
        suffix = 'csv'
    else:
        response = HttpResponse(render_pdf(context), content_type='application/pdf')
        suffix = 'pdf'
    name = 'account-' + str(context['rows'][0]['id']) if context['detail'] else 'accounts'
    response['Content-Disposition'] = f'attachment; filename="flymen-{name}.{suffix}"'
    response['Cache-Control'] = 'private, no-store'
    return response
