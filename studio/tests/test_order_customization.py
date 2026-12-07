import io
import tempfile
from decimal import Decimal
from uuid import uuid4
from PIL import Image
from pypdf import PdfReader
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from studio.models import (Account, Staff, Workspace, Order, OrderStage, StageDefinition,
                           Transaction, CuttingBook, FabricColor, FabricPhoto, OrderBill)


class OrderCustomizationTests(TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        override=override_settings(MEDIA_ROOT=self.folder.name);override.enable();self.addCleanup(override.disable)
        User=get_user_model()
        self.owner=User.objects.create_superuser('owner',password='Local-test-546!')
        self.worker=User.objects.create_user('worker')
        self.other=User.objects.create_user('other')
        self.staff=Staff.objects.create(account=Account.objects.create(name='Worker',kind='staff'),user=self.worker,role='Follow-up')
        Staff.objects.create(account=Account.objects.create(name='Other staff',kind='staff'),user=self.other,role='Follow-up')
        self.bank=Account.objects.create(name='Bank',kind='company',opening_balance=1000)
        self.supplier=Account.objects.create(name='Supplier',kind='supplier')
        self.customer=Account.objects.create(name='Buyer',kind='customer')
        Workspace.objects.get_or_create(pk=1)
        self.client.force_login(self.owner)
        self.today=timezone.localdate().isoformat()
        self.ok('order.save',{'title':'Shirts','customer':self.customer.pk,'placed_on':self.today,'due_on':self.today,'assigned_staff':[self.staff.pk]})
        self.order=Order.objects.get();self.stage=self.order.stages.get(code='cutting')

    def post(self,action,data,staff=False):
        return self.client.post('/api/staff/action/' if staff else '/api/action/',{'action':action,'data':data,
            'revision':Workspace.objects.get(pk=1).revision,'request_id':str(uuid4())},content_type='application/json')

    def ok(self,action,data,staff=False):
        response=self.post(action,data,staff)
        self.assertEqual(response.status_code,200,response.content[:1500])
        return response.json()['state']

    def expense(self,amount,mode='cash',staff=False):
        return self.ok('stage_expense.save',{'stage':self.stage.pk,'kind':'other','date':self.today,'time':'10:42',
            'payment_mode':mode,'from_account':self.bank.pk,'to_account':self.supplier.pk,'amount':amount,'notes':'Fabric purchase'},staff)

    def cutting(self):
        self.ok('cutting.save',{'order':self.order.pk,'name':'Shirt','sizes':['M'],'rows':[{'color':'Product','weight':'2','quantities':{'M':10}}]})
        return CuttingBook.objects.get()

    def test_three_defaults_and_seven_custom_stages_are_order_local(self):
        self.assertEqual(list(self.order.stages.values_list('code',flat=True)),['cutting','costing','billing'])
        self.ok('order.save',{'title':'Another','customer':self.customer.pk,'placed_on':self.today,'due_on':self.today})
        other=Order.objects.latest('pk')
        for i in range(7):
            self.ok('order_stage.add',{'order':self.order.pk,'name':f'Work {i}','position':2})
        self.assertEqual(self.order.stages.count(),10);self.assertEqual(other.stages.count(),3)
        self.ok('order_stage.configure',{'id':self.stage.pk,'name':'Cutting A','position':5})
        self.assertEqual(other.stages.get(code='cutting').name,'Cutting')
        self.assertEqual(list(self.order.stages.values_list('position',flat=True)),list(range(1,11)))
        self.assertEqual(self.post('order_stage.add',{'order':self.order.pk,'name':'Again','code':'cutting'}).status_code,400)
        self.assertEqual(self.post('stage.save',{'name':'Global','position':1}).status_code,400)
        definition=StageDefinition.objects.get(code='cutting');definition.name='Old catalogue changed';definition.save()
        self.stage.refresh_from_db();self.assertEqual(self.stage.name,'Cutting A')

    def test_builtin_can_be_removed_and_readded_without_affecting_other_orders(self):
        costing=self.order.stages.get(code='costing')
        self.ok('order_stage.delete',{'id':costing.pk})
        self.ok('order_stage.add',{'order':self.order.pk,'code':'costing','position':2})
        self.assertEqual(self.order.stages.get(code='costing').name,'Costing')
        self.cutting()
        self.assertEqual(self.post('order_stage.delete',{'id':self.stage.pk}).status_code,400)
        self.client.force_login(self.worker)
        self.assertEqual(self.post('production_stage.save',{'id':self.stage.pk,'name':'Staff rename'},staff=True).status_code,403)

    def test_reopening_a_completed_stage_updates_ready_status(self):
        self.order.stages.exclude(pk=self.stage.pk).delete()
        self.ok('production_stage.save',{'id':self.stage.pk,'state':'done'})
        self.order.refresh_from_db();self.assertEqual(self.order.status,'ready')
        self.ok('production_stage.save',{'id':self.stage.pk,'state':'pending'})
        self.order.refresh_from_db();self.assertEqual(self.order.status,'confirmed')

    def test_credit_label_and_cost_selection_do_not_change_payment_postings(self):
        self.cutting();self.expense('100');state=self.expense('200','credit')
        credit=Transaction.objects.get(payment_mode='credit');cash=Transaction.objects.get(payment_mode='cash')
        p=state['orders'][0]['production']
        self.assertEqual((p['credit_total'],p['cash_total'],p['expense_total']),('200.00','100.00','300.00'))
        bank=next(a for a in state['accounts'] if a['id']==self.bank.pk);self.assertEqual(bank['balance'],'700.00')
        state=self.ok('costing.expenses',{'order':self.order.pk,'selected':[credit.pk]})
        p=state['orders'][0]['production'];self.assertEqual(p['pricing']['expense_total'],'200.00')
        self.assertEqual(p['pricing']['lines'][0]['unit_cost'],'20.0000')
        self.assertEqual(next(a for a in state['accounts'] if a['id']==self.bank.pk)['balance'],'700.00')
        self.ok('bill.apply',{'order':self.order.pk,'date':self.today})
        bill=OrderBill.objects.get();self.assertEqual(bill.total,Decimal('200'))
        self.assertEqual(bill.snapshot['expense_ids'],[credit.pk])
        self.assertEqual(self.post('costing.expenses',{'order':self.order.pk,'selected':[cash.pk,credit.pk]}).status_code,400)
        self.ok('stage_expense.void',{'id':credit.pk,'reason':'Correction'})
        self.assertEqual(self.client.get('/api/state/').json()['orders'][0]['production']['credit_total'],'0.00')
        bill.refresh_from_db();self.assertEqual(bill.total,Decimal('200'))

    def test_cost_selection_is_owner_only_and_rejects_foreign_expenses(self):
        self.cutting();self.expense('100')
        foreign=Transaction.objects.create(kind='payment',from_account=self.bank,to_account=self.supplier,amount=50)
        self.assertEqual(self.post('costing.expenses',{'order':self.order.pk,'selected':[foreign.pk]}).status_code,400)
        self.client.force_login(self.worker)
        self.assertEqual(self.post('costing.expenses',{'order':self.order.pk,'selected':[]},staff=True).status_code,403)
        state=self.expense('50','credit',staff=True)
        self.assertNotIn('accounts',state);self.assertIsNone(state['orders'][0]['production']['pricing'])
        self.assertEqual(state['orders'][0]['production']['credit_total'],'50.00')
        self.client.force_login(self.owner)
        self.ok('costing.expenses',{'order':self.order.pk,'selected':[]})
        self.assertEqual(self.client.get('/api/state/').json()['orders'][0]['production']['pricing']['expense_total'],'0.00')

    def test_daybook_edit_updates_credit_total_preserves_cost_selection_and_stage(self):
        self.expense('100','credit');t=Transaction.objects.get()
        self.ok('costing.expenses',{'order':self.order.pk,'selected':[]})
        data={'id':t.pk,'kind':'payment','order':self.order.pk,'date':self.today,'from_account':self.bank.pk,
            'to_account':self.supplier.pk,'amount':'120','category':t.category,'payment_mode':'cash'}
        state=self.ok('transaction.save',data);t.refresh_from_db()
        self.assertEqual(t.stage_id,self.stage.pk);self.assertFalse(t.include_in_cost)
        self.assertEqual(state['orders'][0]['production']['credit_total'],'0.00')
        self.assertEqual(state['orders'][0]['production']['cash_total'],'120.00')
        self.assertEqual(self.post('transaction.save',{**data,'payment_mode':'bad'}).status_code,400)
        self.assertEqual(self.post('transaction.save',{**data,'kind':'receipt','payment_mode':'credit'}).status_code,400)

    def photo(self,color='blue'):
        output=io.BytesIO();Image.new('RGB',(40,30),color).save(output,'PNG')
        return SimpleUploadedFile('pattern.png',output.getvalue(),content_type='image/png')

    def upload(self,**kwargs):
        data={'name':'Stripes','hex':'','order':self.order.pk,'revision':Workspace.objects.get(pk=1).revision,
            'request_id':str(uuid4()),'photos':[self.photo(),self.photo('red')],**kwargs}
        return self.client.post('/api/fabrics/',data)

    def test_multiple_private_photos_repeat_safely_and_export_in_cutting_pdf(self):
        key=str(uuid4());rev=Workspace.objects.get(pk=1).revision
        response=self.upload(request_id=key,revision=rev)
        self.assertEqual(response.status_code,200,response.content);fabric=FabricColor.objects.get()
        self.assertEqual(fabric.hex,'');self.assertEqual(fabric.photos.count(),2)
        self.assertEqual(self.upload(request_id=key,revision=rev).status_code,200)
        self.assertEqual(FabricPhoto.objects.count(),2)
        book=self.cutting();book.colors.add(fabric)
        response=self.client.get(f'/export/orders/{self.order.pk}/cutting/')
        self.assertEqual(response.status_code,200)
        pdf=PdfReader(io.BytesIO(response.content));self.assertIn('Stripes',''.join(p.extract_text() for p in pdf.pages))
        self.assertGreaterEqual(len(pdf.pages[0].images),3)
        photo=fabric.photos.first()
        with photo.file.open('rb') as content:
            with Image.open(content) as image:self.assertEqual(image.format,'JPEG')
        self.assertEqual(self.client.get(f'/fabric-photos/{photo.pk}/').status_code,200)
        self.client.logout();self.assertEqual(self.client.get(f'/fabric-photos/{photo.pk}/').status_code,401)

    def test_photos_validate_assignment_content_and_last_photo_protection(self):
        self.client.force_login(self.other);self.assertEqual(self.upload().status_code,403)
        self.client.force_login(self.worker);self.assertEqual(self.upload().status_code,200)
        fabric=FabricColor.objects.get();photo=fabric.photos.first()
        self.assertEqual(self.upload(id=fabric.pk,name='Edited').status_code,403)
        self.assertEqual(self.client.get(f'/fabric-photos/{photo.pk}/').status_code,200)
        self.client.force_login(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            self.ok('fabric_color.photo_delete',{'id':photo.pk})
        self.assertEqual(self.post('fabric_color.photo_delete',{'id':fabric.photos.get().pk}).status_code,400)
        bad=SimpleUploadedFile('bad.png',b'<svg><script>bad()</script></svg>',content_type='image/png')
        self.assertEqual(self.upload(name='Bad',photos=[bad]).status_code,400)
        self.assertEqual(self.upload(name='Too many',photos=[self.photo() for _ in range(9)]).status_code,400)
        self.assertEqual(self.upload(name='Empty',photos=[]).status_code,400)
        self.assertEqual(FabricColor.objects.count(),1)
