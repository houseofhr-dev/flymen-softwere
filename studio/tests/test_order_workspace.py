import csv
import io
import json
import tempfile
from pathlib import Path
from uuid import uuid4
from PIL import Image
from pypdf import PdfReader
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from studio.models import Account, Staff, Order, OrderStage, StageDefinition, OrderFile, Workspace, Transaction, RecordChange


class OrderWorkspaceTests(TestCase):
    def setUp(self):
        self.media=tempfile.TemporaryDirectory()
        self.settings_override=override_settings(MEDIA_ROOT=self.media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.media.cleanup)
        User=get_user_model()
        self.owner=User.objects.create_superuser('owner',password='Order-strong-pass-127!')
        self.worker=User.objects.create_user('worker')
        self.outsider=User.objects.create_user('outsider')
        self.staff=Staff.objects.create(user=self.worker,account=Account.objects.create(name='Worker',kind='staff'),role='Tailor')
        Staff.objects.create(user=self.outsider,account=Account.objects.create(name='Outsider',kind='staff'),role='Tailor')
        self.customer=Account.objects.create(name='Customer',kind='customer')
        self.bank=Account.objects.create(name='Bank',kind='company')
        Workspace.objects.create(pk=1)
        self.client.force_login(self.owner)

    def post(self,action,data,**extra):
        return self.client.post('/api/action/',{'action':action,'data':data,'revision':Workspace.objects.get(pk=1).revision,
            'request_id':str(uuid4()),'month':'2026-11',**extra},content_type='application/json')

    def create(self,**extra):
        data={'title':'Production batch','customer':self.customer.pk,'placed_on':'2026-11-01','due_on':'2026-11-28','assigned_staff':[self.staff.pk],'notes':'Sizes to follow',**extra}
        response=self.post('order.save',data)
        self.assertEqual(response.status_code,200,response.content)
        return Order.objects.latest('pk')

    def upload(self,order,kind='mockup',data=b'%PDF-1.7\nmockup',name='mockup.pdf',**extra):
        return self.client.post(f'/api/orders/{order.pk}/files/',{'kind':kind,'revision':Workspace.objects.get(pk=1).revision,
            'request_id':str(uuid4()),'file':SimpleUploadedFile(name,data),**extra})

    def image(self):
        output=io.BytesIO();Image.new('RGB',(80,60),'white').save(output,'PNG');return output.getvalue()

    def test_minimal_order_has_identifier_defaults_and_no_financial_charge(self):
        order=self.create()
        self.assertIsNone(order.quantity);self.assertIsNone(order.unit_price)
        self.assertEqual(order.total,0);self.assertTrue(order.code.startswith('FL-'))
        self.assertEqual(set(order.stages.values_list('name',flat=True)),{'Cutting','Costing','Billing'})
        state=self.client.get('/api/state/').json()
        account=next(a for a in state['accounts'] if a['id']==self.customer.pk)
        self.assertEqual(account['balance'],'0.00');self.assertEqual(account['ledger'],[])
        self.assertEqual(state['orders'][0]['assigned_staff'],[self.staff.pk])

    def test_order_id_is_unique_and_dates_and_customer_are_validated(self):
        order=self.create(code='CUSTOM-27')
        self.assertEqual(order.number,'CUSTOM-27')
        common={'title':'Another','customer':self.customer.pk,'placed_on':'2026-11-01','due_on':'2026-11-28'}
        self.assertEqual(self.post('order.save',{**common,'code':'custom-27'}).status_code,400)
        self.assertEqual(self.post('order.save',{**common,'due_on':'2026-10-01'}).status_code,400)
        self.assertEqual(self.post('order.save',{**common,'customer':self.bank.pk}).status_code,400)
        self.assertEqual(Order.objects.count(),1)

    def test_editing_minimal_fields_preserves_legacy_prices_and_payments(self):
        order=self.create(quantity=20,unit_price='100.25')
        Transaction.objects.create(kind='receipt',from_account=self.customer,to_account=self.bank,order=order,amount='500',date='2026-11-02')
        self.create(id=order.pk,title='Renamed order')
        order.refresh_from_db()
        self.assertEqual(order.quantity,20);self.assertEqual(order.total,2005)
        self.assertEqual(order.transactions.count(),1)
        self.assertEqual(self.post('order.save',{'id':order.pk,'title':'Cancel','customer':self.customer.pk,'placed_on':'2026-11-01','due_on':'2026-11-28','status':'cancelled'}).status_code,400)

    def test_order_stage_identity_and_custom_stage_management(self):
        order=self.create();cutting=order.stages.get(code='cutting')
        other=self.create(title='Other order')
        self.assertEqual(self.post('order_stage.configure',{'id':cutting.pk,'name':'Cutting room','position':2}).status_code,200)
        cutting.refresh_from_db();self.assertEqual(cutting.code,'cutting')
        self.assertEqual(other.stages.get(code='cutting').name,'Cutting')
        self.assertEqual(self.post('stage.save',{'name':'Global change','position':2}).status_code,400)
        self.assertEqual(self.post('order_stage.add',{'order':order.pk,'name':'Quality check','position':2}).status_code,200)
        self.assertEqual(self.post('order_stage.add',{'order':order.pk,'name':'Quality check','position':2}).status_code,400)
        row=order.stages.get(name='Quality check')
        self.assertFalse(other.stages.filter(name='Quality check').exists())
        self.assertEqual(self.post('order_stage.delete',{'id':row.pk}).status_code,200)
        self.assertEqual(list(order.stages.values_list('position',flat=True)),[1,2,3])
        self.assertFalse(StageDefinition.objects.filter(name='Quality check').exists())

    def test_stage_progress_is_attributed_and_does_not_post_money(self):
        order=self.create();cutting=order.stages.get(code='cutting');costing=order.stages.get(code='costing')
        self.assertEqual(self.post('order_stage.save',{'id':cutting.pk,'state':'active','notes':'Start cutting'}).status_code,200)
        self.assertEqual(self.post('order_stage.save',{'id':costing.pk,'state':'active'}).status_code,200)
        cutting.refresh_from_db();order.refresh_from_db()
        self.assertEqual(cutting.state,'pending');self.assertEqual(order.stages.get(state='active').pk,costing.pk)
        self.assertEqual(self.post('order_stage.save',{'id':costing.pk,'state':'done','notes':'Review cost later'}).status_code,200)
        costing.refresh_from_db();self.assertEqual(costing.updated_by,'owner')
        self.assertEqual(RecordChange.objects.filter(kind='order',record_id=order.pk).count(),4)
        self.assertEqual(Transaction.objects.count(),0)
        self.client.force_login(self.worker)
        self.assertEqual(self.post('order_stage.save',{'id':costing.pk,'state':'pending'}).status_code,403)

    def test_upload_download_scope_cover_validation_and_no_public_media_route(self):
        order=self.create()
        result=self.upload(order);self.assertEqual(result.status_code,200,result.content)
        item=OrderFile.objects.get()
        self.assertTrue(Path(item.file.path).exists())
        response=self.client.get(f'/order-files/{item.pk}/')
        self.assertEqual(response.status_code,200);self.assertIn('attachment',response['Content-Disposition']);response.close()
        self.assertEqual(self.client.get(f'/order-files/{item.pk}/?preview=1').status_code,400)
        self.assertEqual(self.upload(order,kind='cover',data=b'<svg><script>alert(1)</script></svg>',name='bad.png').status_code,400)
        cover=self.upload(order,kind='cover',data=self.image(),name='cover.png')
        self.assertEqual(cover.status_code,200,cover.content)
        cover_id=cover.json()['id']
        response=self.client.get(f'/order-files/{cover_id}/?preview=1');self.assertEqual(response['Content-Type'],'image/png');response.close()
        self.client.force_login(self.worker)
        response=self.client.get(f'/order-files/{item.pk}/');self.assertEqual(response.status_code,200);response.close()
        self.assertEqual(self.upload(order).status_code,403)
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(f'/order-files/{item.pk}/').status_code,403)
        self.client.logout();self.assertEqual(self.client.get(f'/order-files/{item.pk}/').status_code,401)
        self.assertEqual(self.client.get('/media/'+item.file.name).status_code,404)

    def test_upload_retry_conflict_and_cover_replacement(self):
        order=self.create();key=str(uuid4());rev=Workspace.objects.get(pk=1).revision
        first=self.upload(order,request_id=key,revision=rev)
        retry=self.upload(order,request_id=key,revision=rev)
        self.assertEqual(first.status_code,200);self.assertEqual(retry.json()['id'],first.json()['id'])
        self.assertEqual(OrderFile.objects.count(),1)
        self.assertEqual(self.upload(order,request_id=key,data=b'different').status_code,400)
        self.assertEqual(self.upload(order,revision=rev).status_code,409)
        self.assertEqual(self.upload(order,kind='cover',data=self.image(),name='one.png').status_code,200)
        self.assertEqual(self.upload(order,kind='cover',data=self.image(),name='two.png').status_code,200)
        self.assertEqual(order.files.filter(kind='cover').count(),1)
        self.assertEqual(order.files.get(name='one.png').kind,'media')
        self.assertEqual(len(list(Path(self.media.name).rglob('*'))),5)  # two directories, three files

    def test_file_removal_cleans_storage_after_commit_and_has_audit(self):
        order=self.create();self.upload(order)
        item=OrderFile.objects.get();path=Path(item.file.path)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.post('order_file.delete',{'id':item.pk}).status_code,200)
        self.assertFalse(path.exists());self.assertFalse(OrderFile.objects.exists())
        self.assertTrue(RecordChange.objects.filter(kind='order',record_id=order.pk,action='file.delete').exists())

    def test_account_directory_pdf_and_csv_have_matching_filtered_rows(self):
        Account.objects.create(name='West', kind='customer', opening_balance=40)
        Account.objects.create(name='North', kind='customer', opening_balance=90)
        Account.objects.create(name='South', kind='customer', opening_balance=-30)
        Account.objects.create(name='East', kind='supplier', opening_balance=50)
        params = {'account_type': 'kind:customer', 'balance': 'positive', 'sort': 'balance-desc'}
        response = self.client.get('/export/accounts/', params)
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertIn('flymen-accounts.pdf', response['Content-Disposition'])
        text = PdfReader(io.BytesIO(response.content)).pages[0].extract_text()
        self.assertIn('ACCOUNT DIRECTORY', text)
        self.assertIn('Above zero', text)
        self.assertLess(text.index('North'), text.index('West'))
        self.assertNotIn('South', text)
        self.assertNotIn('East', text)
        response = self.client.get('/export/accounts/', {**params, 'format': 'csv'})
        rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual([r['Account'] for r in rows], ['North', 'West'])

    def test_statement_prints_each_page_and_preserves_filtered_running_balance(self):
        for number in range(40):
            Transaction.objects.create(
                kind='receipt', date='2026-10-31' if not number else '2026-11-01',
                from_account=self.customer, to_account=self.bank, amount=10,
                category=f'Cotton{number:02d}' if number != 1 else 'Printing',
            )
        params = {'id': self.bank.pk, 'q': 'cotton', 'from': '2026-11-01', 'to': '2026-11-01'}
        response = self.client.get('/export/accounts/', params)
        self.assertIn(f'flymen-account-{self.bank.pk}.pdf', response['Content-Disposition'])
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        pages = PdfReader(io.BytesIO(response.content)).pages
        self.assertGreater(len(pages), 1)
        texts = [page.extract_text() for page in pages]
        for page_text in texts:
            self.assertIn('ACCOUNT STATEMENT', page_text)
        text = '\n'.join(texts)
        self.assertNotIn('Cotton00', text)
        self.assertNotIn('Printing', text)
        self.assertIn('Cotton02', texts[0])
        self.assertIn('Cotton39', texts[-1])
        response = self.client.get('/export/accounts/', {**params, 'format': 'csv'})
        rows = list(csv.DictReader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 38)
        self.assertEqual(rows[0]['Running balance'], '30.00')
        self.assertEqual(rows[-1]['Running balance'], '400.00')
        self.client.force_login(self.worker)
        for extension in ['pdf', 'csv']:
            response = self.client.get('/export/accounts/', {**params, 'format': extension})
            self.assertEqual(response.status_code, 403)

    def test_account_exports_follow_list_and_detail_filters(self):
        self.customer.phone='+919876543210';self.customer.address='12 Factory Road';self.customer.opening_balance=100;self.customer.opening_description='Earlier balance';self.customer.save()
        hidden=Account.objects.create(name='Hidden archived account',kind='other',archived=True)
        response=self.client.get('/export/accounts/?q=Customer&format=csv')
        self.assertEqual(response.status_code,200);text=response.content.decode('utf-8-sig')
        self.assertIn('12 Factory Road',text);self.assertNotIn('Hidden archived',text);self.assertNotIn('Bank',text)
        response=self.client.get(f'/export/accounts/?id={self.customer.pk}')
        text='\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(response.content)).pages)
        self.assertIn('Customer',text);self.assertIn('Earlier balance',text);self.assertIn('Account daybook',text)
        self.assertEqual(self.client.get('/export/accounts/?id=999999').status_code,400)
        self.assertEqual(self.client.get(f'/export/accounts/?id={self.customer.pk}&from=invalid').status_code,400)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get('/export/accounts/').status_code,403)
        self.client.logout();self.assertEqual(self.client.get('/export/accounts/').status_code,401)
