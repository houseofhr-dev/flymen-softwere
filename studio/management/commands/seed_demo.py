"""Optional sample records. Never run against a populated business workspace."""
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from studio.models import Account, Order, Staff, Event, Transaction, Workspace, Activity


class Command(BaseCommand):
    help = 'Add clearly fictional demo records to an empty workspace. Does not create a login.'

    @transaction.atomic
    def handle(self, *args, **options):
        if Order.objects.exists() or Staff.objects.exists() or Transaction.objects.exists() or Event.objects.exists() or Account.objects.exclude(kind='company').exists():
            raise CommandError('Demo data can only be added to an empty workspace.')
        if Account.objects.exclude(opening_balance=0).exists():
            raise CommandError('Existing account balances must be zero before adding demo records.')
        today = timezone.localdate()
        first = today.replace(day=1)
        bank, _ = Account.objects.get_or_create(name='Business bank', defaults={'kind': 'company'})
        cash, _ = Account.objects.get_or_create(name='Cash in hand', defaults={'kind': 'company'})
        bank.opening_balance = Decimal('248500.00')
        bank.save()
        cash.opening_balance = Decimal('18000.00')
        cash.save()
        customers = [Account.objects.create(name=name, kind='customer', notes='Fictional demo account')
                     for name in ['Northline Studio', 'Studio Eight', 'Everyday Supply']]
        supplier = Account.objects.create(name='Loom Textiles', kind='supplier', opening_balance='-92000', notes='Fictional demo supplier')
        trims = Account.objects.create(name='Fine Finish Accessories', kind='supplier', opening_balance='-15000')
        rent = Account.objects.create(name='Workshop rent', kind='other')
        employees = []
        for name, role, salary in [('Arjun Kumar', 'Cutting master', '28000'), ('Nisha Thomas', 'Production lead', '32000'), ('Rahul Das', 'Tailor', '22000'), ('Meera S', 'Quality & finishing', '24000')]:
            account = Account.objects.create(name=name, kind='staff')
            employees.append(account)
            Staff.objects.create(account=account, role=role, salary=salary, joined_on=first-timedelta(days=180), notes='Fictional demo staff member')
        orders = []
        for i, (title, quantity, price, stage) in enumerate([
            ('Everyday oversized tees', 400, '420.00', 'stitching'),
            ('Studio essentials · sweatshirts', 180, '780.00', 'cutting'),
            ('The core collection · polos', 250, '560.00', 'finishing'),
            ('Classic cotton shirts', 120, '640.00', 'confirmed'),
        ]):
            orders.append(Order.objects.create(title=title, customer=customers[i%3], quantity=quantity,
                unit_price=price, status=stage, placed_on=first, due_on=today+timedelta(days=3+i*3),
                notes='Demo order · S / M / L / XL size mix. Confirm the approved sample before bulk production.'))
        def payment(kind, source, target, amount, day, category, order=None):
            Transaction.objects.create(kind=kind, from_account=source, to_account=target, amount=amount,
                date=first+timedelta(days=min(day-1, today.day-1)), category=category, order=order,
                notes='Fictional demo transaction')
        payment('receipt', customers[0], bank, '48000', 2, 'Order advance', orders[0])
        payment('payment', bank, supplier, '34000', 4, 'Fabric', orders[0])
        payment('receipt', customers[1], bank, '42000', 7, 'Order advance', orders[1])
        payment('payment', bank, rent, '18000', 8, 'Rent')
        payment('payment', bank, employees[0], '14000', 10, 'Salary')
        payment('receipt', customers[2], bank, '56000', 12, 'Customer payment', orders[2])
        payment('payment', bank, supplier, '24000', 14, 'Fabric', orders[1])
        payment('payment', bank, trims, '6500', 17, 'Trims & accessories', orders[2])
        payment('receipt', customers[0], bank, '36000', 20, 'Customer payment', orders[0])
        payment('transfer', bank, cash, '5000', 20, 'Cash withdrawal')
        payment('payment', cash, employees[2], '4000', 21, 'Salary advance')
        Event.objects.create(title='Review the next production batch', date=today, kind='production')
        Event.objects.create(title='Fabric delivery · Loom Textiles', date=today+timedelta(days=2), kind='reminder')
        Event.objects.create(title='Team salary payments', date=today+timedelta(days=5), kind='payment')
        workspace, _ = Workspace.objects.get_or_create(pk=1)
        workspace.revision += 1
        workspace.save()
        Activity.objects.create(description='Fictional demo workspace loaded', actor='Demo setup')
        self.stdout.write(self.style.SUCCESS('Demo records added. All names and transactions are fictional.'))
