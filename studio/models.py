from decimal import Decimal
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q, F
from django.utils import timezone


class Workspace(models.Model):
    company_name = models.CharField(max_length=120, default='Flymen Clothing')
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(max_length=1000, blank=True)
    revision = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)


class AccountCategory(models.Model):
    name = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class AuditedRecord(models.Model):
    created_by = models.CharField(max_length=150, blank=True)
    updated_by = models.CharField(max_length=150, blank=True)
    updated_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.CharField(max_length=150, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class Account(AuditedRecord):
    TYPES = [('company', 'Company / cash & bank'), ('customer', 'Customer'),
             ('supplier', 'Supplier'), ('staff', 'Staff'), ('other', 'Other')]
    name = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=12, choices=TYPES)
    category = models.ForeignKey(AccountCategory, null=True, blank=True, on_delete=models.SET_NULL, related_name='accounts')
    opening_description = models.CharField(max_length=500, blank=True)
    pin_code = models.CharField(max_length=6, blank=True)
    locality = models.CharField(max_length=120, blank=True)
    district = models.CharField(max_length=120, blank=True)
    state = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=1000, blank=True)
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(max_length=2000, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Staff(AuditedRecord):
    account = models.OneToOneField(Account, on_delete=models.PROTECT, related_name='staff_profile')
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name='employee')
    login_enabled = models.BooleanField(default=True)
    role = models.CharField(max_length=100)
    joined_on = models.DateField(default=timezone.localdate)
    salary = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    notes = models.TextField(max_length=2000, blank=True)
    archived = models.BooleanField(default=False)


class StageDefinition(models.Model):
    name = models.CharField(max_length=80, unique=True)
    code = models.CharField(max_length=30, unique=True, null=True, blank=True)
    position = models.PositiveIntegerField(default=0)
    archived = models.BooleanField(default=False)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ['position', 'id']


class Order(AuditedRecord):
    STATUSES = [('draft', 'Draft'), ('confirmed', 'Confirmed'), ('cutting', 'Cutting'),
                ('stitching', 'Stitching'), ('finishing', 'Finishing'), ('costing', 'Costing'), ('billing', 'Billing'), ('ready', 'Ready'),
                ('delivered', 'Delivered'), ('cancelled', 'Cancelled')]
    code = models.CharField(max_length=40, unique=True, null=True, blank=True)
    current_stage = models.ForeignKey(StageDefinition, null=True, blank=True, on_delete=models.PROTECT, related_name='current_orders')
    title = models.CharField(max_length=160)
    customer = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='orders')
    quantity = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0.01'))])
    status = models.CharField(max_length=15, choices=STATUSES, default='confirmed')
    placed_on = models.DateField(default=timezone.localdate)
    due_on = models.DateField()
    notes = models.TextField(max_length=3000, blank=True)
    assigned_staff = models.ManyToManyField(Staff, blank=True, related_name='assigned_orders')
    created_at = models.DateTimeField(auto_now_add=True)
    pricing_mode = models.CharField(max_length=12, default='legacy', choices=[('legacy', 'Legacy pricing'), ('production', 'Production billing')])
    archived = models.BooleanField(default=False)
    deletion_reason = models.CharField(max_length=300, blank=True)
    costing_extras = models.JSONField(null=True, blank=True)
    costing_commissions = models.JSONField(null=True, blank=True)
    selling_price_override = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True,
                                                 validators=[MinValueValidator(Decimal('0.01'))])

    def require_active(self):
        if self.archived:
            from django.core.exceptions import ValidationError
            raise ValidationError('Restore this order from the recycle bin before making changes.')

    @property
    def number(self):
        return self.code or f'FL-{self.pk:04d}'

    @property
    def total(self):
        if self.pricing_mode == 'production':
            return sum((bill.total for bill in self.bills.all() if not bill.void), Decimal('0.00'))
        return self.quantity * self.unit_price if self.quantity is not None and self.unit_price is not None else Decimal('0.00')

    @property
    def posted(self):
        return self.status not in ('draft', 'cancelled')


class OrderReference(models.Model):
    """Immutable journal identity after an order and its production data are removed."""
    id = models.PositiveBigIntegerField(primary_key=True)
    number = models.CharField(max_length=40, unique=True)
    title = models.CharField(max_length=160)
    customer = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='order_references')
    placed_on = models.DateField()
    total = models.DecimalField(max_digits=24, decimal_places=2)
    quantity = models.PositiveIntegerField(null=True)
    updated_by = models.CharField(max_length=150)


class Transaction(AuditedRecord):
    KINDS = [('receipt', 'Receipt'), ('payment', 'Payment'), ('transfer', 'Transfer'), ('credit', 'Credit / payable')]
    kind = models.CharField(max_length=12, choices=KINDS)
    date = models.DateField(default=timezone.localdate)
    from_account = models.ForeignKey(Account, null=True, blank=True, on_delete=models.PROTECT, related_name='outgoing')
    to_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='incoming')
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal('0.01'))])
    category = models.CharField(max_length=80, default='General')
    reference = models.CharField(max_length=120, blank=True)
    notes = models.TextField(max_length=2000, blank=True)
    order = models.ForeignKey(Order, null=True, blank=True, on_delete=models.PROTECT, related_name='transactions')
    order_reference = models.ForeignKey(OrderReference, null=True, editable=False, on_delete=models.PROTECT, related_name='transactions')
    void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    stage = models.ForeignKey('OrderStage', null=True, blank=True, on_delete=models.PROTECT, related_name='expenses')
    cutting_book = models.ForeignKey('CuttingBook', null=True, blank=True, on_delete=models.PROTECT, related_name='expenses')
    expense_type = models.CharField(max_length=10, blank=True, choices=[('travel', 'Travel'), ('other', 'Other')])
    time = models.TimeField(null=True, blank=True)
    tags = models.JSONField(default=list)
    affect_from = models.BooleanField(default=True)
    affect_to = models.BooleanField(default=True)
    posting_balances = models.JSONField(default=dict)
    payment_mode = models.CharField(max_length=6, choices=[('cash', 'Cash'), ('credit', 'Credit')], default='cash')
    include_in_cost = models.BooleanField(default=True)

    class Meta:
        ordering = ['-date', '-id']
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name='positive_transaction'),
            models.CheckConstraint(condition=~Q(from_account=F('to_account')), name='different_accounts'),
            models.CheckConstraint(condition=Q(kind='credit', from_account__isnull=True, affect_from=False, affect_to=True, payment_mode='credit') | (~Q(kind='credit') & Q(from_account__isnull=False, payment_mode='cash')), name='credit_has_only_payable_account'),
        ]

    @property
    def number(self):
        return f'TX-{self.pk:05d}'

    def account_effects(self):
        if self.kind == 'credit':
            return [(self.to_account_id, -self.amount)]
        return [(self.from_account_id, -self.amount if self.affect_from else Decimal('0')),
                (self.to_account_id, self.amount if self.affect_to else Decimal('0'))]


class Event(AuditedRecord):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='authored_events')
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='calendar_events')
    title = models.CharField(max_length=160)
    date = models.DateField(default=timezone.localdate)
    kind = models.CharField(max_length=16, choices=[('reminder', 'Reminder'), ('payment', 'Payment'),
                                                  ('production', 'Production'), ('meeting', 'Meeting')], default='reminder')
    notes = models.TextField(max_length=2000, blank=True)
    completed = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)


class Activity(models.Model):
    description = models.CharField(max_length=300)
    actor = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']


class MutationReceipt(models.Model):
    key = models.UUIDField(unique=True)
    digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)


class OwnerPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='display_preferences')
    theme = models.CharField(max_length=8, choices=[('light', 'Light'), ('dark', 'Dark')], default='light')
    interface_size = models.CharField(max_length=10, choices=[('small', 'Small'), ('standard', 'Standard'), ('large', 'Large')], default='small')
    accent = models.CharField(max_length=12, choices=[('blue', 'Blue'), ('emerald', 'Emerald'), ('violet', 'Violet'), ('amber', 'Amber'), ('rose', 'Rose'), ('neutral', 'Neutral')], default='blue')


class Notice(AuditedRecord):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='notices')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='authored_notices')
    title = models.CharField(max_length=160)
    body = models.TextField(max_length=5000, blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)


class RecordChange(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name='record_changes')
    kind = models.CharField(max_length=30)
    record_id = models.PositiveBigIntegerField()
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=30)
    description = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-id']


class OpeningEntry(models.Model):
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name='opening_entries')
    date = models.DateField(default=timezone.localdate)
    amount = models.DecimalField(max_digits=15, decimal_places=2)
    before = models.DecimalField(max_digits=14, decimal_places=2)
    after = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=500)
    actor = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class OrderStage(AuditedRecord):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='stages')
    definition = models.ForeignKey(StageDefinition, null=True, blank=True, on_delete=models.PROTECT, related_name='order_stages')
    name = models.CharField(max_length=80, default='Stage')
    code = models.CharField(max_length=10, blank=True, default='', choices=[('', 'Custom'), ('cutting', 'Cutting'), ('costing', 'Costing'), ('billing', 'Billing')])
    position = models.PositiveIntegerField(default=0)
    state = models.CharField(max_length=15, choices=[('pending', 'Pending'), ('active', 'In progress'), ('done', 'Complete')], default='pending')
    notes = models.TextField(max_length=3000, blank=True)

    class Meta:
        ordering = ['position', 'id']
        constraints = [models.UniqueConstraint(fields=['order', 'code'], condition=~Q(code=''), name='one_builtin_per_order')]


def order_file_path(instance, filename):
    from uuid import uuid4
    return f'orders/{instance.order_id}/{uuid4().hex}'


class OrderFile(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='files')
    file = models.FileField(upload_to=order_file_path)
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=12, choices=[('cover', 'Cover'), ('mockup', 'Mockup'), ('media', 'Media')])
    size = models.PositiveBigIntegerField()
    image_type = models.CharField(max_length=30, blank=True)
    uploaded_by = models.CharField(max_length=150)
    uploaded_at = models.DateTimeField(default=timezone.now)
    request_key = models.UUIDField(unique=True)
    digest = models.CharField(max_length=64)


class CuttingBook(AuditedRecord):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='cutting_books')
    name = models.CharField(max_length=120)
    sizes = models.JSONField(default=list)
    rows = models.JSONField(default=list)
    weight_override = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    weight_reason = models.CharField(max_length=300, blank=True)
    notes = models.TextField(max_length=3000, blank=True)
    extras = models.JSONField(default=list)
    commissions = models.JSONField(default=list)
    colors = models.ManyToManyField('FabricColor', blank=True, related_name='products')

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['order', 'name'], name='unique_order_product')]


class QuantityChange(AuditedRecord):
    stage = models.ForeignKey(OrderStage, on_delete=models.PROTECT, related_name='quantity_changes')
    book = models.ForeignKey(CuttingBook, on_delete=models.PROTECT, related_name='quantity_changes')
    delta = models.IntegerField()
    reason = models.CharField(max_length=500)
    void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['id']
        constraints = [models.CheckConstraint(condition=~Q(delta=0), name='nonzero_quantity_change')]


class OrderBill(AuditedRecord):
    order = models.ForeignKey(Order, null=True, on_delete=models.PROTECT, related_name='bills')
    order_reference = models.ForeignKey(OrderReference, null=True, editable=False, on_delete=models.PROTECT, related_name='bills')
    date = models.DateField(default=timezone.localdate)
    due_on = models.DateField(null=True, blank=True)
    quantity = models.PositiveIntegerField()
    expense_total = models.DecimalField(max_digits=14, decimal_places=2)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    snapshot = models.JSONField(default=dict)
    void = models.BooleanField(default=False)
    void_reason = models.CharField(max_length=300, blank=True)
    closed = models.BooleanField(default=False)
    write_off = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ['-id']
        constraints = [
            models.UniqueConstraint(fields=['order'], condition=Q(void=False), name='one_active_order_bill'),
            models.CheckConstraint(condition=Q(order__isnull=False, order_reference__isnull=True) |
                                   Q(order__isnull=True, order_reference__isnull=False), name='bill_has_one_order_source'),
        ]

    @property
    def source(self):
        return self.order or self.order_reference

    @property
    def number(self):
        return f'BILL-{self.pk:05d}'


class BillCommission(models.Model):
    bill = models.ForeignKey(OrderBill, on_delete=models.CASCADE, related_name='commission_entries')
    staff = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name='commissions')
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)


class FabricColor(AuditedRecord):
    name = models.CharField(max_length=60, unique=True)
    hex = models.CharField(max_length=7, default='#808080', blank=True)
    upload_key = models.UUIDField(null=True, blank=True, unique=True)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ['name']


class TransactionTag(models.Model):
    name = models.CharField(max_length=40, unique=True)
    balance_rule = models.CharField(max_length=16, default='normal', choices=[
        ('normal', 'Both balances change'), ('skip-sender', 'Sender unchanged'),
        ('skip-receiver', 'Receiver unchanged'), ('skip-both', 'Both unchanged')])

    class Meta:
        ordering = ['name']


class TransactionRevision(models.Model):
    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name='revisions')
    snapshot = models.JSONField(default=dict)
    actor = models.CharField(max_length=150)
    changed_at = models.DateTimeField(default=timezone.now)


class DaybookHidden(models.Model):
    key = models.CharField(max_length=100, unique=True)
    actor = models.CharField(max_length=150)
    created_at = models.DateTimeField(default=timezone.now)


class BillAdjustment(models.Model):
    bill = models.ForeignKey(OrderBill, on_delete=models.PROTECT, related_name='adjustments')
    kind = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True)
    actor = models.CharField(max_length=150)
    created_at = models.DateTimeField(default=timezone.now)


def fabric_photo_path(instance, filename):
    from uuid import uuid4
    return f'fabrics/{instance.fabric_id}/{uuid4().hex}.jpg'


class FabricPhoto(models.Model):
    fabric = models.ForeignKey(FabricColor, on_delete=models.CASCADE, related_name='photos')
    file = models.FileField(upload_to=fabric_photo_path)
    uploaded_by = models.CharField(max_length=150)
    uploaded_at = models.DateTimeField(default=timezone.now)
    size = models.PositiveIntegerField()
