import io
from decimal import Decimal
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from pypdf import PdfReader
from studio.models import (Account, Workspace, Transaction, TransactionTag, TransactionRevision,
    Order, OrderBill, BillAdjustment, DaybookHidden, CuttingBook, FabricColor, Staff)
from studio.daybook import balances


class DaybookCuttingTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser('owner', password='Testing-password-2026')
        self.client.force_login(self.owner)
        Workspace.objects.get_or_create(pk=1)
        self.bank = Account.objects.create(name='Bank', kind='company', opening_balance='1000')
        self.customer = Account.objects.create(name='Buyer', kind='customer')
        self.supplier = Account.objects.create(name='Supplier', kind='supplier')
        self.today = timezone.localdate().isoformat()
        self.payment = {'kind':'payment', 'date':self.today, 'time':'11:31', 'from_account':self.bank.pk,
            'to_account':self.supplier.pk, 'amount':'100.10', 'category':'Fabric', 'notes':'Paid fabric', 'tags':[]}

    def post(self, action, data, staff=False, **extra):
        return self.client.post('/api/staff/action/' if staff else '/api/action/', {'action':action, 'data':data,
            'revision':Workspace.objects.get(pk=1).revision, 'request_id':str(uuid4()), **extra}, content_type='application/json')

    def ok(self, action, data, **extra):
        r = self.post(action, data, **extra)
        self.assertEqual(r.status_code, 200, r.content[:1500])
        return r.json()['state']

    def order(self):
        self.ok('order.save', {'customer':self.customer.pk, 'title':'Collar shirt', 'placed_on':self.today, 'due_on':self.today})
        return Order.objects.latest('pk')

    def test_edit_replaces_effect_once_retains_history_and_retry_is_idempotent(self):
        self.ok('transaction.save', self.payment)
        item=Transaction.objects.get()
        self.assertEqual(item.posting_balances['from'], {'before':'1000.00','after':'899.90'})
        key=str(uuid4()); rev=Workspace.objects.get(pk=1).revision
        changed={**self.payment,'id':item.pk,'amount':'250.25','notes':'Corrected fabric receipt'}
        self.ok('transaction.save', changed, request_id=key, revision=rev)
        self.ok('transaction.save', changed, request_id=key, revision=rev)
        self.assertEqual(Transaction.objects.count(), 1)
        self.assertEqual(TransactionRevision.objects.count(), 1)
        self.assertEqual(TransactionRevision.objects.get().snapshot['amount'], '100.10')
        self.assertEqual(balances()[self.bank.pk], Decimal('749.75'))
        item.refresh_from_db(); self.assertEqual(item.posting_balances['from']['before'], '1000.00')
        self.assertEqual(self.post('transaction.save', {**changed,'amount':'-5'}).status_code,400)
        item.refresh_from_db(); self.assertFalse(item.void); self.assertEqual(item.amount,Decimal('250.25'))
        self.assertEqual(TransactionRevision.objects.count(),1)

    def test_tag_rules_rename_and_delete_never_retroactively_change_postings(self):
        self.ok('transaction_tag.save', {'name':'Memo','balance_rule':'skip-sender'})
        tag=TransactionTag.objects.get()
        self.ok('transaction.save',{**self.payment,'tags':['Memo']})
        item=Transaction.objects.get()
        self.assertEqual(balances()[self.bank.pk],Decimal('1000'))
        self.assertEqual(balances()[self.supplier.pk],Decimal('100.10'))
        self.ok('transaction_tag.save',{'id':tag.pk,'name':'Memo renamed','balance_rule':'normal'})
        self.ok('transaction.save',{**self.payment,'id':item.pk,'tags':['Memo renamed'],'amount':'120'})
        self.assertEqual(balances()[self.bank.pk],Decimal('1000'))
        self.ok('transaction_tag.delete',{'id':tag.pk})
        self.assertEqual(balances()[self.bank.pk],Decimal('1000'))
        item.refresh_from_db(); self.assertEqual(item.tags,[]); self.assertFalse(item.affect_from)
        self.ok('transaction.void',{'id':item.pk,'reason':'Wrong memo'})
        self.assertEqual(balances()[self.supplier.pk],Decimal('0'))

    def test_owner_can_record_between_any_distinct_accounts_but_transfer_requires_company(self):
        self.ok('transaction.save',{**self.payment,'from_account':self.customer.pk})
        self.assertEqual(balances()[self.customer.pk],Decimal('-100.10'))
        self.assertEqual(self.post('transaction.save',{**self.payment,'kind':'transfer'}).status_code,400)

    def test_clear_hides_history_without_changing_money_or_allowing_later_edit(self):
        self.ok('transaction.save',self.payment); item=Transaction.objects.get(); before=balances()
        result=self.ok('daybook.clear',{'keys':[f'transaction:{item.pk}']})
        self.assertNotIn(f'transaction:{item.pk}', [r['key'] for r in result['daybook']]); self.assertEqual(balances(),before)
        self.assertEqual(Transaction.objects.count(),1); self.assertEqual(DaybookHidden.objects.count(),1)
        self.assertEqual(self.post('transaction.void',{'id':item.pk,'reason':'Late change'}).status_code,400)
        self.assertEqual(self.post('transaction.save',{**self.payment,'id':item.pk}).status_code,400)

    def test_close_writeoff_reopen_and_receipt_cap_keep_customer_ledger_exact(self):
        order=self.order()
        bill=OrderBill.objects.create(order=order,date=self.today,quantity=10,expense_total=100,total=500,snapshot={})
        receipt={**self.payment,'kind':'receipt','from_account':self.customer.pk,'to_account':self.bank.pk,'amount':'100','order':order.pk}
        self.ok('transaction.save',receipt)
        self.ok('bill.close',{'id':bill.pk,'write_off':True,'reason':'Approved discount'})
        self.assertEqual(balances()[self.customer.pk],Decimal('0'))
        bill.refresh_from_db(); self.assertEqual(bill.write_off,Decimal('400'));self.assertTrue(bill.closed)
        self.assertEqual(self.post('transaction.save',receipt).status_code,400)
        self.assertEqual(self.post('bill.void',{'id':bill.pk,'reason':'Cancel'}).status_code,400)
        state=self.ok('bill.reopen',{'id':bill.pk,'reason':'Continue collection'})
        self.assertEqual(balances()[self.customer.pk],Decimal('400'))
        buyer=next(a for a in state['accounts'] if a['id']==self.customer.pk)
        self.assertEqual(buyer['ledger'][-1]['balance'],'400.00')
        self.assertEqual(BillAdjustment.objects.count(),2)
        self.assertEqual(self.post('transaction.save',{**receipt,'amount':'401'}).status_code,400)
        self.ok('transaction.save',{**receipt,'amount':'400'})
        self.assertEqual(balances()[self.customer.pk],Decimal('0'))

    def test_close_without_writeoff_retains_pending(self):
        order=self.order(); bill=OrderBill.objects.create(order=order,date=self.today,quantity=1,expense_total=10,total=50,snapshot={})
        self.ok('bill.close',{'id':bill.pk,'reason':'Production complete'})
        self.assertEqual(balances()[self.customer.pk],Decimal('50'))

    def test_filters_pdf_csv_and_staff_export_permissions(self):
        self.ok('transaction.save',self.payment)
        self.ok('transaction.save',{**self.payment,'time':'15:22','amount':'77','notes':'Afternoon-only'})
        query=f'?account={self.bank.pk}&time_from=14:00&kind=payment'
        response=self.client.get('/export/daybook/'+query)
        self.assertEqual(response.status_code,200)
        text=' '.join(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages).split())
        self.assertIn('Afternoon-only',text);self.assertNotIn('Paid fabric',text)
        csv=self.client.get('/export/daybook/'+query+'&format=csv').content.decode()
        self.assertIn('Afternoon-only',csv);self.assertNotIn('Paid fabric',csv)
        worker=get_user_model().objects.create_user('worker')
        Staff.objects.create(account=Account.objects.create(name='Tailor',kind='staff'),user=worker,role='Follow-up')
        self.client.force_login(worker)
        self.assertEqual(self.client.get('/export/daybook/').status_code,403)
        self.assertEqual(self.post('transaction.save',self.payment,staff=True).status_code,403)

    def test_product_row_supports_multiple_colours_and_custom_sizes(self):
        order=self.order()
        self.ok('fabric_color.save',{'name':'Navy','hex':'#122844'})
        self.ok('fabric_color.save',{'name':'Ivory','hex':'#ffffee'})
        ids=list(FabricColor.objects.values_list('pk',flat=True))
        payload={'order':order.pk,'name':'Korean collar','sizes':['M','XL'], 'colors':ids,
            'rows':[{'color':'Product','weight':'10.125','quantities':{'M':10,'XL':20}}]}
        self.ok('cutting.save',payload); book=CuttingBook.objects.get()
        self.assertEqual(book.colors.count(),2)
        self.assertEqual(self.post('fabric_color.save',{'name':'navy','hex':'#ffffff'}).status_code,400)
        self.assertEqual(self.post('fabric_color.save',{'name':'Bad','hex':'red;url()'}).status_code,400)
        csv=self.client.get(f'/export/orders/{order.pk}/cutting/?format=csv').content.decode()
        self.assertIn('"Ivory, Navy",10.125,10,20,30',csv)
        self.ok('fabric_color.archive',{'id':ids[0]})
        self.ok('cutting.save',{**payload,'id':book.pk})
        self.assertEqual(self.post('cutting.save',{**payload,'name':'Another'}).status_code,400)
        self.assertEqual(CuttingBook.objects.count(),1)
        pdf=self.client.get(f'/export/orders/{order.pk}/cutting/')
        self.assertEqual(pdf.status_code,200)
        text=' '.join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
        self.assertIn('Ivory',text);self.assertIn('Navy',text)

    def test_staff_colour_creation_is_assigned_order_scoped_and_stage_payment_requires_distinct_accounts(self):
        order=self.order(); worker=get_user_model().objects.create_user('worker')
        staff=Staff.objects.create(account=Account.objects.create(name='Tailor',kind='staff'),user=worker,role='Follow-up')
        self.client.force_login(worker)
        self.assertEqual(self.post('fabric_color.save',{'order':order.pk,'name':'Blue','hex':'#0000ff'},staff=True).status_code,403)
        order.assigned_staff.add(staff)
        result=self.ok('fabric_color.save',{'order':order.pk,'name':'Blue','hex':'#0000ff'},staff=True)
        self.assertNotIn('accounts',result)
        self.assertEqual(self.post('fabric_color.save',{'order':order.pk,'id':FabricColor.objects.get().pk,'name':'Blue','hex':'#000000'},staff=True).status_code,403)
        self.assertEqual(self.post('stage_expense.save',{**self.payment,'kind':'other','stage':order.stages.first().pk,'from_account':self.supplier.pk},staff=True).status_code,400)
