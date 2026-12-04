import io
import json
from uuid import uuid4
from decimal import Decimal
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from pypdf import PdfReader
from studio.models import Account, AccountCategory, Staff, Order, Transaction, Event, Notice, Workspace, OpeningEntry, RecordChange
from studio.services import snapshot
from studio.calendar_export import calendar_context, render_calendar_pdf

PASSWORD = 'A-test-strong-pass-914!'


class StaffPlanningAccountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser('admin', password=PASSWORD)
        cls.partner = User.objects.create_user('partner', password=PASSWORD)
        cls.worker = User.objects.create_user('worker', password=PASSWORD)
        cls.other_worker = User.objects.create_user('otherworker', password=PASSWORD)
        cls.bank = Account.objects.create(name='Bank', kind='company')
        cls.customer = Account.objects.create(name='Customer', kind='customer')
        cls.staff = Staff.objects.create(account=Account.objects.create(name='Worker', kind='staff'), user=cls.worker, role='Tailor', salary='20000')
        cls.other_staff = Staff.objects.create(account=Account.objects.create(name='Other worker', kind='staff'), user=cls.other_worker, role='Cutter', salary='30000')
        cls.assigned = Order.objects.create(title='Assigned work', customer=cls.customer, quantity=10, unit_price=100, placed_on='2026-11-01', due_on='2026-11-24', status='stitching')
        cls.assigned.assigned_staff.add(cls.staff)
        cls.hidden_order = Order.objects.create(title='Private unassigned job', customer=cls.customer, quantity=2, unit_price=900, placed_on='2026-11-01', due_on='2026-11-24')
        Workspace.objects.create(pk=1)

    def setUp(self):
        self.client.force_login(self.admin)

    def post(self, action, data, staff=False, **extra):
        body = {'action': action, 'data': data, 'revision': Workspace.objects.get(pk=1).revision,
                'request_id': str(uuid4()), 'month': '2026-11', **extra}
        return self.client.post('/api/staff/action/' if staff else '/api/action/', body, content_type='application/json')

    def create_staff(self, **extra):
        return self.post('staff.save', {'name': 'New worker', 'role': 'Finishing', 'joined_on': '2026-11-01', 'salary': '15000',
            'username': 'newworker', 'new_password': PASSWORD, 'password_confirm': PASSWORD, 'access': 'active', **extra})

    def event(self, scope='company', **extra):
        response = self.post('event.save', {'title': 'Test event', 'date': '2026-11-24', 'kind': 'meeting', 'scope': scope, 'notes': 'All details', **extra})
        self.assertEqual(response.status_code, 200, response.content)
        return Event.objects.latest('pk')

    def account(self, **extra):
        return self.post('account.save', {'name': 'New account', 'kind': 'supplier', 'opening_balance': '-500.25',
            'opening_description': 'Previous fabric due', 'phone': '+919876543210', 'pin_code': '110001',
            'locality': 'New Delhi', 'district': 'Central Delhi', 'state': 'Delhi', 'address': '12 Test Street', **extra})

    def test_staff_creation_is_atomic_hashes_password_and_creates_linked_account(self):
        result = self.create_staff()
        self.assertEqual(result.status_code, 200, result.content)
        staff = Staff.objects.get(user__username='newworker')
        self.assertEqual(staff.account.kind, 'staff')
        self.assertTrue(staff.user.check_password(PASSWORD))
        self.assertFalse(staff.user.is_superuser or staff.user.is_staff)
        self.assertNotIn(PASSWORD, result.content.decode())
        count = Account.objects.count()
        self.assertEqual(self.create_staff(name='Clash', username='worker').status_code, 400)
        self.assertEqual(Account.objects.count(), count)
        self.assertEqual(self.create_staff(name='No login', username='', new_password='', password_confirm='').status_code, 400)
        self.client.force_login(self.partner)
        self.assertEqual(self.create_staff().status_code, 403)

    def test_admin_can_reset_and_disable_staff_login(self):
        self.create_staff()
        staff = Staff.objects.get(user__username='newworker')
        session = Client(); session.force_login(staff.user)
        self.assertEqual(self.create_staff(id=staff.pk, new_password='Fresh-password-295!', password_confirm='Fresh-password-295!').status_code, 200)
        self.assertEqual(session.get('/api/staff/state/').status_code, 401)
        self.assertEqual(self.create_staff(id=staff.pk, new_password='', password_confirm='', access='disabled').status_code, 200)
        self.assertFalse(session.login(username='newworker', password='Fresh-password-295!'))
        self.post('staff.trash', {'id': staff.pk}); self.post('staff.restore', {'id': staff.pk})
        staff.user.refresh_from_db(); self.assertFalse(staff.user.is_active)

    def test_staff_only_sees_assigned_orders_and_own_payments(self):
        Transaction.objects.create(kind='payment', from_account=self.bank, to_account=self.staff.account, amount='250', date='2026-11-24', category='Own salary')
        Transaction.objects.create(kind='payment', from_account=self.bank, to_account=self.other_staff.account, amount='900', date='2026-11-24', category='Secret payment')
        self.client.force_login(self.worker)
        state = self.client.get('/api/staff/state/?month=2026-11').json()
        self.assertEqual([o['id'] for o in state['orders']], [self.assigned.pk])
        self.assertEqual(state['summary']['received'], '250.00')
        for text in ('Secret payment', '30000', 'unit_price', 'Private unassigned job'):
            self.assertNotIn(text, json.dumps(state))
        self.assertNotIn('accounts', state)
        for choices in state['expense_accounts'].values():
            self.assertTrue(all(set(row) == {'id', 'name'} for row in choices))
        for url in ('/api/state/', '/export/backup/', '/export/transactions/'):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.post('account.save', {}, staff=True).status_code, 403)
        self.assertEqual(self.post('order.save', {'id': self.assigned.pk}, staff=True).status_code, 403)
        html = self.client.get('/').content.decode()
        self.assertIn('employee.js', html)
        self.assertNotIn('href="#accounts"', html)
        self.assertNotIn('href="#settings"', html)
        self.assigned.assigned_staff.clear()
        self.assertEqual(self.client.get('/api/staff/state/').json()['orders'], [])

    def test_staff_profile_cannot_change_role_or_salary_or_another_user(self):
        self.client.force_login(self.worker)
        data = {'name': 'Renamed worker', 'username': 'renamed', 'email': 'worker@example.com', 'phone': '123', 'id': self.other_worker.pk, 'salary': '90000', 'is_superuser': True}
        self.assertEqual(self.post('staff_profile.save', data, staff=True).status_code, 400)
        self.assertEqual(self.post('staff_profile.save', {**data, 'current_password': PASSWORD}, staff=True).status_code, 200)
        self.worker.refresh_from_db();self.staff.refresh_from_db();self.staff.account.refresh_from_db()
        self.assertEqual(self.worker.username, 'renamed');self.assertFalse(self.worker.is_superuser)
        self.assertEqual(self.staff.salary, Decimal('20000'));self.assertEqual(self.staff.account.name, 'Renamed worker')
        second = Client();second.force_login(self.worker)
        self.assertEqual(self.client.post('/password/', {'old_password': PASSWORD, 'new_password1': 'Changed-secret-874!', 'new_password2': 'Changed-secret-874!'}).status_code, 302)
        self.assertEqual(self.client.get('/api/staff/state/').status_code, 200)
        self.assertEqual(second.get('/api/staff/state/').status_code, 401)

    def test_staff_cannot_be_managed_as_owner_or_count_as_last_owner(self):
        self.assertEqual(self.post('owner.delete', {'id': self.worker.pk}).status_code, 403)
        self.assertEqual(self.post('owner.save', {'id': self.worker.pk}).status_code, 403)
        state = self.client.get('/api/state/').json()
        self.assertNotIn(self.worker.pk, [o['id'] for o in state['owners']])
        self.partner.delete()
        self.assertEqual(self.post('owner.delete', {'id': self.admin.pk}).status_code, 400)

    def test_owner_and_staff_personal_events_remain_private(self):
        personal = self.event('personal', title='Owner private')
        company = self.event('company', title='Shared meeting')
        self.client.force_login(self.partner)
        data = self.client.get('/api/state/').json()
        self.assertNotIn('Owner private', json.dumps(data))
        self.assertIn('Shared meeting', json.dumps(data))
        self.assertEqual(self.post('event.save', {'id': personal.pk, 'title': 'Intrusion'}).status_code, 403)
        self.client.force_login(self.worker)
        response = self.post('event.save', {'title': 'Staff private', 'date': '2026-11-24', 'kind': 'reminder', 'scope': 'personal', 'owner': self.admin.pk}, staff=True)
        self.assertEqual(response.status_code, 200, response.content)
        own = Event.objects.latest('pk');self.assertEqual(own.owner_id, self.worker.pk)
        self.assertEqual(self.post('event.trash', {'id': company.pk}, staff=True).status_code, 403)
        self.client.force_login(self.admin)
        self.assertNotIn('Staff private', json.dumps(self.client.get('/api/state/').json()))
        self.assertEqual(self.post('event.delete', {'id': own.pk}).status_code, 403)

    def test_company_staff_posts_edit_permissions_and_attribution_history(self):
        self.client.force_login(self.worker)
        result = self.post('event.save', {'title': 'Shared staff event', 'date': '2026-11-24', 'kind': 'production', 'scope': 'company'}, staff=True)
        self.assertEqual(result.status_code, 200)
        event = Event.objects.latest('pk')
        self.client.force_login(self.other_worker)
        self.assertEqual(self.post('event.complete', {'id': event.pk}, staff=True).status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.post('event.complete', {'id': event.pk}).status_code, 200)
        self.assertEqual(self.post('event.trash', {'id': event.pk}).status_code, 200)
        row = next(r for r in self.client.get('/api/state/').json()['recycle_bin'] if r['id'] == event.pk and r['kind'] == 'event')
        self.assertEqual(row['deleted_by'], 'admin')
        self.post('event.restore', {'id': event.pk})
        self.post('activity.clear', {})
        row = next(r for r in self.client.get('/api/state/').json()['events'] if r['id'] == event.pk)
        self.assertEqual(row['created_by'], 'worker')
        self.assertEqual([c['actor'] for c in row['history']], ['admin', 'admin', 'admin', 'worker'])
        self.assertEqual(self.post('event.save', {'id': event.pk, 'scope': 'personal'}).status_code, 400)

    def test_noticeboard_scopes_exports_and_recycling(self):
        self.post('notice.save', {'title': 'Owner secret note', 'body': 'Private body', 'scope': 'personal'})
        self.post('notice.save', {'title': 'Company note', 'body': '=SUM(A1)\nFull note', 'scope': 'company'})
        notice = Notice.objects.latest('pk')
        self.client.force_login(self.worker)
        self.assertNotIn('Owner secret', json.dumps(self.client.get('/api/staff/state/').json()))
        self.assertEqual(self.post('notice.trash', {'id': notice.pk}, staff=True).status_code, 403)
        self.post('notice.save', {'title': 'My private note', 'body': 'Only mine', 'scope': 'personal'}, staff=True)
        for fmt in ('csv', 'pdf'):
            response = self.client.get('/export/notices/?scope=personal&format='+fmt)
            self.assertEqual(response.status_code, 200)
            text = response.content.decode('utf-8-sig') if fmt == 'csv' else '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
            self.assertIn('My private note', text);self.assertNotIn('Owner secret', text);self.assertNotIn('Company note', text)
        csv = self.client.get('/export/notices/?scope=company&format=csv').content.decode('utf-8-sig')
        self.assertIn("'=SUM(A1)", csv)
        self.assertEqual(self.client.get('/export/notices/?scope=invalid').status_code, 400)
        own = Notice.objects.latest('pk')
        self.post('notice.trash', {'id': own.pk}, staff=True)
        self.assertNotIn('My private note', self.client.get('/export/notices/?scope=personal&format=csv').content.decode())
        self.post('notice.restore', {'id': own.pk}, staff=True)
        self.assertEqual(self.post('notice.delete', {'id': own.pk}, staff=True).status_code, 400)
        self.post('notice.trash', {'id': own.pk}, staff=True)
        self.assertEqual(self.post('notice.delete', {'id': own.pk}, staff=True).status_code, 200)

    def test_calendar_pdf_scopes_months_assignments_and_read_only(self):
        self.event('personal', title='Private owner reminder')
        event = self.event('company', title='Shared meeting')
        Event.objects.create(title='Archived secret', date='2026-11-24', archived=True)
        Event.objects.create(title='Next month secret', date='2026-12-24')
        self.client.force_login(self.worker)
        revision = Workspace.objects.get(pk=1).revision
        response = self.client.get('/export/calendar/?month=2026-11&scope=company')
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
        self.assertIn('Shared meeting', text);self.assertIn('Assigned work', text)
        for hidden in ('Private owner reminder','Archived secret','Next month secret','Private unassigned job'):
            self.assertNotIn(hidden,text)
        self.assertEqual(Workspace.objects.get(pk=1).revision, revision)
        self.assertEqual(self.client.get('/export/calendar/?month=wrong').status_code, 400)
        self.assertEqual(self.client.get('/export/calendar/?scope=invalid').status_code, 400)
        self.client.logout();self.assertEqual(self.client.get('/export/calendar/').status_code, 401)

    def test_pdf_six_week_calendar_and_full_long_notes(self):
        # August 2026 spans six Monday-first weeks. Dense cells must stay on page one.
        for day in (1,3,10,17,24,31):
            for index in range(3):
                Event.objects.create(title=f'Long event {day} {index} '+('W'*120), date=f'2026-08-{day:02}', notes=('Detailed note line. '*90)+' FINAL-SENTINEL')
        context = calendar_context('2026-08', self.admin)
        pdf = PdfReader(io.BytesIO(render_calendar_pdf(context)))
        first = pdf.pages[0].extract_text()
        self.assertIn('31', first)
        text = '\n'.join(p.extract_text() for p in pdf.pages)
        self.assertEqual(text.count('FINAL-SENTINEL'),18)
        self.assertEqual(len(PdfReader(io.BytesIO(render_calendar_pdf(calendar_context('2027-02', self.admin)))).pages),1)

    def test_staff_exports_scoped_and_backup_excludes_credentials_private_data(self):
        self.event('personal', title='Private backup exclusion')
        self.post('notice.save', {'title': 'Private board exclusion', 'scope': 'personal'})
        backup = self.client.get('/export/backup/').json()
        self.assertNotIn('Private backup exclusion', str(backup));self.assertNotIn('Private board exclusion', str(backup))
        self.assertTrue(all(r['fields']['user'] is None for r in backup if r['model']=='studio.staff'))
        self.client.force_login(self.worker)
        response = self.client.get('/export/staff/?format=csv')
        self.assertIn('Worker', response.content.decode());self.assertNotIn('Other worker', response.content.decode())
        self.assertEqual(self.client.get(f'/export/staff/?id={self.other_staff.pk}').status_code,403)
        response = self.client.get('/export/staff/')
        text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
        self.assertIn('Worker', text);self.assertNotIn(PASSWORD,text)

    def test_categories_rename_delete_and_address_validation(self):
        self.assertEqual(self.post('category.save', {'name': 'Fabric'}).status_code,200)
        category=AccountCategory.objects.get()
        self.assertEqual(self.post('category.save', {'name': 'fabric'}).status_code,400)
        self.assertEqual(self.post('category.save', {'name': 'Others'}).status_code,400)
        self.assertEqual(self.account(category=category.pk).status_code,200)
        account=Account.objects.get(name='New account')
        self.assertEqual(account.pin_code,'110001')
        self.post('category.save', {'id':category.pk,'name':'Textiles'})
        state=self.client.get('/api/state/').json();row=next(r for r in state['accounts'] if r['id']==account.pk)
        self.assertEqual(row['category_name'],'Textiles')
        self.post('category.delete',{'id':category.pk});account.refresh_from_db();self.assertIsNone(account.category_id)
        self.assertEqual(self.account(name='Bad PIN',pin_code='123').status_code,400)
        self.client.force_login(self.worker);self.assertEqual(self.client.get('/api/pincode/?pin=110001').status_code,403)

    @patch('studio.pincodes.urlopen')
    def test_pin_lookup_validation_and_manual_fallback(self, fetch):
        self.assertEqual(self.client.get('/api/pincode/?pin=bad').status_code,400)
        fetch.assert_not_called()
        fetch.return_value.__enter__.return_value.read.return_value=json.dumps([{'Status':'Success','PostOffice':[{'Name':'Test locality','District':'Test district','State':'Test state','Pincode':'110001'}]}]).encode()
        response=self.client.get('/api/pincode/?pin=110001')
        self.assertEqual(response.json()['localities'][0]['locality'],'Test locality')
        self.assertEqual(fetch.call_args.args[0].full_url,'https://api.postalpincode.in/pincode/110001')
        fetch.side_effect=OSError('offline')
        self.assertEqual(self.client.get('/api/pincode/?pin=560001').status_code,503)

    def test_opening_balance_history_cash_exclusion_corrections_and_pov(self):
        response=self.account();self.assertEqual(response.status_code,200,response.content)
        account=Account.objects.get(name='New account')
        state=response.json()['state'];row=next(r for r in state['accounts'] if r['id']==account.pk)
        self.assertEqual(row['balance'],'-500.25');self.assertEqual(row['ledger'][0]['payment'],'500.25')
        self.assertEqual(state['summary']['payments'],'0.00');self.assertEqual(OpeningEntry.objects.count(),1)
        self.assertEqual(self.account(id=account.pk,opening_balance='0').status_code,400)
        response=self.account(id=account.pk,opening_balance='0',balance_reason='Balance settled before migration')
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(OpeningEntry.objects.count(),2)
        row=next(r for r in response.json()['state']['accounts'] if r['id']==account.pk)
        self.assertEqual(row['balance'],'0.00');self.assertEqual(row['ledger'][-1]['receipt'],'500.25')
        self.assertEqual(row['ledger'][-1]['balance'],'0.00')
        self.assertEqual(self.account(id=account.pk,opening_balance='0',opening_description='Description only').status_code,200)
        self.assertEqual(OpeningEntry.objects.count(),2)
        csv=self.client.get('/export/transactions/').content.decode();self.assertIn('Previous fabric due',csv);self.assertIn('non-cash',csv)
        self.post('account.trash',{'id':account.pk});self.assertEqual(self.post('account.delete',{'id':account.pk}).status_code,400)

    def test_real_payment_pov_and_opening_retry_do_not_double_count(self):
        key=str(uuid4())
        body={'name':'Retry account','kind':'customer','opening_balance':'100','opening_description':'Earlier invoice'}
        revision=Workspace.objects.get(pk=1).revision
        self.assertEqual(self.post('account.save',body,request_id=key,revision=revision).status_code,200)
        self.assertEqual(self.post('account.save',body,request_id=key,revision=revision).status_code,200)
        self.assertEqual(OpeningEntry.objects.count(),1)
        account=Account.objects.get(name='Retry account')
        response=self.post('transaction.save',{'kind':'receipt','from_account':account.pk,'to_account':self.bank.pk,'amount':'40','date':'2026-11-24','category':'Payment received'})
        self.assertEqual(response.status_code,200,response.content)
        state=response.json()['state'];rows={a['id']:a for a in state['accounts']}
        self.assertEqual(rows[account.pk]['balance'],'60.00');self.assertEqual(rows[self.bank.pk]['balance'],'40.00')
        source=next(r for r in rows[account.pk]['ledger'] if r['cash']);target=next(r for r in rows[self.bank.pk]['ledger'] if r['cash'])
        self.assertEqual(source['payment'],'40.00');self.assertEqual(target['receipt'],'40.00')
        self.assertEqual(state['summary']['receipts'],'40.00')

    def test_single_searchable_type_resolves_without_kind_or_category_fields(self):
        self.post('category.save', {'name': 'Printing units'})
        category=AccountCategory.objects.get(name='Printing units')
        values={'name':'Print partner','account_type':f'category:{category.pk}','opening_balance':'0','phone':'9876543210'}
        response=self.post('account.save',values)
        self.assertEqual(response.status_code,200,response.content)
        account=Account.objects.get(name='Print partner')
        self.assertEqual(account.phone,'+919876543210')
        self.assertEqual(account.kind,'other');self.assertEqual(account.category_id,category.pk)
        row=next(a for a in response.json()['state']['accounts'] if a['id']==account.pk)
        self.assertEqual(row['type_name'],'Printing units')
        self.assertEqual(row['type_key'],f'category:{category.pk}')
        response=self.post('order.save',{'title':'Custom type order','customer':account.pk,'quantity':2,'unit_price':'100',
            'status':'confirmed','placed_on':'2026-11-01','due_on':'2026-11-28'})
        self.assertEqual(response.status_code,200,response.content)
        self.assertEqual(self.post('account.save',{**values,'id':account.pk,'account_type':'kind:company'}).status_code,400)
        self.post('category.delete',{'id':category.pk});account.refresh_from_db()
        self.assertEqual(account.kind,'other');self.assertIsNone(account.category_id)

    def test_type_selection_cannot_reclassify_existing_bank_balances(self):
        self.post('category.save', {'name':'Banking partner'})
        category=AccountCategory.objects.get(name='Banking partner')
        response=self.post('account.save',{'id':self.bank.pk,'name':self.bank.name,'account_type':f'category:{category.pk}','opening_balance':'0'})
        self.assertEqual(response.status_code,200,response.content)
        self.bank.refresh_from_db();self.assertEqual(self.bank.kind,'company')
        self.assertEqual(self.post('account.save',{'name':'Invalid','account_type':'kind:hacker','opening_balance':'0'}).status_code,400)
        self.assertEqual(self.post('account.save',{'name':'Invalid','account_type':'category:99999','opening_balance':'0'}).status_code,400)
        self.assertEqual(self.post('category.save',{'name':'Cash & bank'}).status_code,400)

    def test_indian_phone_prefix_normalization_and_legacy_contact_preservation(self):
        for index,value in enumerate(('9876543210','+91 98765 43210','(98765) 43210')):
            response=self.post('account.save',{'name':f'Contact {index}','account_type':'kind:other','opening_balance':'0','phone':value})
            self.assertEqual(response.status_code,200,response.content)
            self.assertEqual(Account.objects.get(name=f'Contact {index}').phone,'+919876543210')
        self.assertEqual(self.post('account.save',{'name':'Bad phone','account_type':'kind:other','opening_balance':'0','phone':'12345'}).status_code,400)
        self.customer.phone='12345';self.customer.save()
        response=self.post('account.save',{'id':self.customer.pk,'name':self.customer.name,'account_type':'kind:customer','opening_balance':'0','phone':'12345'})
        self.assertEqual(response.status_code,200,response.content)

    def test_staff_and_owners_can_publish_company_events_and_notes_by_default(self):
        self.event('company',title='Owner shared reminder')
        self.post('notice.save',{'title':'Owner shared note','body':'Team instructions'})
        self.client.force_login(self.worker)
        state=self.client.get('/api/staff/state/').json()
        self.assertIn('Owner shared reminder',json.dumps(state));self.assertIn('Owner shared note',json.dumps(state))
        self.assertEqual(self.post('event.save',{'title':'Worker shared reminder','date':'2026-11-28','kind':'production'},staff=True).status_code,200)
        self.assertEqual(self.post('notice.save',{'title':'Worker shared note','body':'Team progress'},staff=True).status_code,200)
        self.assertIsNone(Event.objects.get(title='Worker shared reminder').owner_id)
        self.assertIsNone(Notice.objects.get(title='Worker shared note').owner_id)
        self.client.force_login(self.other_worker)
        state=self.client.get('/api/staff/state/').json()
        self.assertIn('Worker shared reminder',json.dumps(state));self.assertIn('Worker shared note',json.dumps(state))
        self.client.force_login(self.admin)
        state=self.client.get('/api/state/').json()
        self.assertIn('Worker shared reminder',json.dumps(state));self.assertIn('Worker shared note',json.dumps(state))
