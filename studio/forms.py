from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from .models import Account, Order, OrderReference, Transaction, Event, Workspace, OwnerPreference, Staff, Notice


class AccountForm(forms.ModelForm):
    class Meta:
        model = Account
        fields = ['name', 'kind', 'category', 'opening_balance', 'opening_description', 'phone', 'email', 'pin_code', 'locality', 'district', 'state', 'address', 'notes']

    def clean_pin_code(self):
        import re
        value = self.cleaned_data.get('pin_code', '').strip()
        if value and not re.fullmatch(r'[1-9][0-9]{5}', value):
            raise forms.ValidationError('Enter a valid six-digit PIN code.')
        return value

    def clean_phone(self):
        import re
        value = self.cleaned_data.get('phone', '').strip()
        if self.instance.pk and value == self.instance.phone:
            return value
        value = re.sub(r'[\s()-]', '', value)
        if value.startswith('+91'):
            value = value[3:]
        if not value:
            return ''
        if not re.fullmatch(r'[0-9]{10}', value):
            raise forms.ValidationError('Enter a 10-digit phone number.')
        return '+91' + value


class OrderForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ['code', 'title', 'customer', 'quantity', 'unit_price', 'status', 'placed_on', 'due_on', 'notes', 'assigned_staff']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_staff'].queryset = Staff.objects.filter(archived=False)

    def clean_code(self):
        import re
        value = (self.cleaned_data.get('code') or '').strip()
        if value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. /-]{0,39}', value):
            raise forms.ValidationError('Use letters, numbers, spaces, dots, slashes or hyphens for the order ID.')
        legacy = re.fullmatch(r'FL-(\d+)', value, re.I)
        if legacy and Order.objects.filter(pk=int(legacy[1]), code__isnull=True).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('This order ID is already in use.')
        if value and (Order.objects.filter(code__iexact=value).exclude(pk=self.instance.pk).exists() or
                      OrderReference.objects.filter(number__iexact=value).exists()):
            raise forms.ValidationError('This order ID is already in use.')
        return value or None

    def clean(self):
        values = super().clean()
        if bool(values.get('quantity')) != bool(values.get('unit_price')):
            raise forms.ValidationError('Legacy pricing needs both quantity and unit price.')
        if values.get('customer') and (values['customer'].kind in ('company', 'staff') or values['customer'].archived):
            self.add_error('customer', 'Choose an active customer or business contact.')
        if values.get('placed_on') and values.get('due_on') and values['due_on'] < values['placed_on']:
            self.add_error('due_on', 'Delivery must be on or after the order date.')
        if (values.get('quantity') or 0) > 1000000:
            self.add_error('quantity', 'Enter 1,000,000 pieces or fewer.')
        if values.get('quantity') and values.get('unit_price') and values['quantity'] * values['unit_price'] > 999999999999:
            self.add_error('unit_price', 'The total order value must be below ₹1 trillion.')
        return values


class TransactionForm(forms.ModelForm):
    def __init__(self, data=None, *args, **kwargs):
        if data is not None:
            data = data.copy()
            mode = data.get('payment_mode', 'credit' if data.get('kind') == 'credit' else 'cash')
            if data.get('kind') == 'payment' and mode == 'credit':
                data['kind'] = 'credit'
            if data.get('kind') == 'credit':
                data['from_account'] = ''
                mode = 'credit'
            data['payment_mode'] = mode
        super().__init__(data, *args, **kwargs)

    class Meta:
        model = Transaction
        fields = ['kind', 'date', 'from_account', 'to_account', 'amount', 'category', 'reference', 'notes', 'order', 'payment_mode']

    def clean(self):
        values = super().clean()
        source, target = values.get('from_account'), values.get('to_account')
        kind = values.get('kind')
        if kind != 'credit' and not source:
            self.add_error('from_account', 'Select a From account for a cash entry.')
        if kind != 'credit' and values.get('payment_mode') != 'cash':
            self.add_error('payment_mode', 'Only Credit entries use credit mode.')
        if kind == 'credit':
            self.instance.affect_from, self.instance.affect_to = False, True
        if target and target.archived:
            self.add_error('to_account', 'Restore this account from the recycle bin first.')
        if kind == 'credit' and target and target.kind == 'company':
            self.add_error('to_account', 'Select the supplier, staff member or contact owed money, not cash or bank.')
        if source and target:
            if source == target:
                raise forms.ValidationError('Choose two different accounts.')
            if source.archived or target.archived:
                raise forms.ValidationError('Restore the account from the recycle bin first.')
            if kind == 'transfer' and (source.kind != 'company' or target.kind != 'company'):
                raise forms.ValidationError('Transfers move between company accounts.')
        order = values.get('order')
        if order:
            if order.archived:
                self.add_error('order', 'Restore this order from the recycle bin before recording money against it.')
            if not order.posted:
                self.add_error('order', 'Confirm this order before recording money against it.')
            if kind == 'receipt' and source and order.customer_id != source.pk:
                self.add_error('from_account', 'Choose this order’s customer.')
            if kind == 'transfer':
                self.add_error('order', 'Internal transfers cannot be linked to an order.')
            if values.get('date') and values['date'] < order.placed_on:
                self.add_error('date', 'An order transaction cannot predate the order.')
        return values


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = ['title', 'date', 'kind', 'notes']


class WorkspaceForm(forms.ModelForm):
    class Meta:
        model = Workspace
        fields = ['company_name', 'email', 'phone', 'address']


class StaffForm(forms.Form):
    name = forms.CharField(max_length=120)
    role = forms.CharField(max_length=100)
    phone = forms.CharField(max_length=30, required=False)
    email = forms.EmailField(required=False)
    joined_on = forms.DateField()
    salary = forms.DecimalField(max_digits=14, decimal_places=2, min_value=0)
    notes = forms.CharField(max_length=2000, required=False, widget=forms.Textarea)
    username = get_user_model()._meta.get_field('username').formfield(required=False)
    new_password = forms.CharField(required=False, max_length=256, widget=forms.PasswordInput)
    password_confirm = forms.CharField(required=False, max_length=256, widget=forms.PasswordInput)
    access = forms.ChoiceField(required=False, choices=[('active', 'Active'), ('disabled', 'Disabled')])


class StaffProfileForm(forms.Form):
    name = forms.CharField(max_length=120)
    phone = forms.CharField(max_length=30, required=False)
    email = forms.EmailField(required=False)
    username = get_user_model()._meta.get_field('username').formfield()
    current_password = forms.CharField(required=False, widget=forms.PasswordInput)


class ProfileForm(forms.ModelForm):
    current_password = forms.CharField(required=False, widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ['first_name', 'last_name', 'username', 'email']

    def clean(self):
        values = super().clean()
        if values.get('username') != self.initial.get('username'):
            if not self.instance.check_password(values.get('current_password', '')):
                self.add_error('current_password', 'Confirm your current password to change your username.')
        return values


class PreferenceForm(forms.ModelForm):
    def __init__(self, data=None, *args, **kwargs):
        if data is not None:
            data = data.copy()
            data.setdefault('accent', getattr(kwargs.get('instance'), 'accent', 'blue'))
        super().__init__(data, *args, **kwargs)

    class Meta:
        model = OwnerPreference
        fields = ['theme', 'interface_size', 'accent']


class OwnerForm(forms.ModelForm):
    role = forms.ChoiceField(choices=[('owner', 'Owner'), ('superuser', 'Superuser')])
    access = forms.ChoiceField(choices=[('active', 'Active'), ('disabled', 'Disabled')])
    new_password = forms.CharField(required=False, max_length=256, widget=forms.PasswordInput)
    password_confirm = forms.CharField(required=False, max_length=256, widget=forms.PasswordInput)
    current_password = forms.CharField(required=False, widget=forms.PasswordInput)

    class Meta:
        model = get_user_model()
        fields = ['username', 'first_name', 'last_name', 'email']

    def clean(self):
        values = super().clean()
        password = values.get('new_password', '')
        if not self.instance.pk and not password:
            self.add_error('new_password', 'Set a password for the new owner.')
        if password != values.get('password_confirm', ''):
            self.add_error('password_confirm', 'Passwords do not match.')
        if password:
            candidate = get_user_model()(**{key: values.get(key, '') for key in self.Meta.fields})
            try:
                validate_password(password, candidate)
            except forms.ValidationError as error:
                self.add_error('new_password', error)
        return values


class NoticeForm(forms.ModelForm):
    class Meta:
        model = Notice
        fields = ['title', 'body']
