"""Manual Chrome workflow check. Uses ONLY the isolated port-8001 QA database.
Run its server with FLYMEN_ENV_FILE='' DATABASE_URL='' MEDIA_BACKEND=local
FLYMEN_DATABASE=/private/tmp/flymen-ui-qa.sqlite3. Never point it at business data.
"""
import os
import sys
import secrets
import io
from PIL import Image, ImageDraw
from pathlib import Path
from datetime import timedelta
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.update(DJANGO_SETTINGS_MODULE='flymen.settings', FLYMEN_ENV_FILE='', DATABASE_URL='',
                  MEDIA_BACKEND='local', FLYMEN_DATABASE='/private/tmp/flymen-ui-qa.sqlite3', DJANGO_DEBUG='1')
import django
django.setup()
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone
from studio.models import Account, Staff, Workspace, OwnerPreference
from playwright.sync_api import sync_playwright, expect

suffix = secrets.token_hex(3)
User = get_user_model()
owner = User.objects.create_superuser('production_owner_' + suffix, password=secrets.token_urlsafe(24))
worker = User.objects.create_user('production_staff_' + suffix)
bank = Account.objects.create(name='QA Bank ' + suffix, kind='company', opening_balance='10000')
supplier = Account.objects.create(name='QA Supplier ' + suffix, kind='supplier')
customer = Account.objects.create(name='QA Customer ' + suffix, kind='customer')
staff = Staff.objects.create(account=Account.objects.create(name='QA Tailor ' + suffix, kind='staff'), user=worker, role='Tailor')
ws, _ = Workspace.objects.get_or_create(pk=1)
OwnerPreference.objects.create(user=owner, theme='light', interface_size='small')
clients = []
for user in (owner, worker):
    c = Client(HTTP_HOST='127.0.0.1'); c.force_login(user); clients.append(c)
today = timezone.localdate()
response = clients[0].post('/api/action/', {'action':'order.save', 'revision':ws.revision, 'request_id':str(uuid4()),
    'data':{'title':'Production review '+suffix, 'customer':customer.pk, 'assigned_staff':[staff.pk],
            'placed_on':(today-timedelta(days=10)).isoformat(), 'due_on':(today+timedelta(days=5)).isoformat()}}, content_type='application/json')
assert response.status_code == 200, response.content[:1000]
record = response.json()['state']['orders'][0]
order_id = record['id']
for name, position in [('Stitching',2),('Printing',3)]:
    response=clients[0].post('/api/action/', {'action':'order_stage.add','revision':Workspace.objects.get(pk=1).revision,
        'request_id':str(uuid4()),'data':{'order':order_id,'name':name,'position':position}},content_type='application/json')
    assert response.status_code==200,response.content[:1000]
record=next(o for o in response.json()['state']['orders'] if o['id']==order_id)
stages = {s['name']:s['id'] for s in record['stages']}
patterns=[]
for background in ['navy','brown']:
    pic=Image.new('RGB',(100,100),background);draw=ImageDraw.Draw(pic)
    for x in range(0,100,15):draw.line((x,0,x,100),fill='white',width=3)
    out=io.BytesIO();pic.save(out,'PNG');patterns.append({'name':background+'-stripe.png','mimeType':'image/png','buffer':out.getvalue()})

BASE = 'http://127.0.0.1:8001'
ART = ROOT/'artifacts'; ART.mkdir(exist_ok=True)
def cookie(c):
    return {'name':'sessionid','value':c.cookies['sessionid'].value,'domain':'127.0.0.1','path':'/','httpOnly':True,'sameSite':'Lax'}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get('CHROME_PATH','/Applications/Google Chrome 2.app/Contents/MacOS/Google Chrome'))
    ctx = browser.new_context(viewport={'width':1440,'height':1000}, reduced_motion='reduce')
    ctx.add_cookies([cookie(clients[0])]); page = ctx.new_page(); errors=[]
    page.on('pageerror', lambda e:errors.append(str(e)))
    page.goto(BASE+f'/#orders/{order_id}', wait_until='networkidle')
    expect(page.locator('.production-summary')).to_contain_text('5 days left')
    page.get_by_role('link',name='Open cutting book',exact=True).click()
    page.get_by_role('link',name='Add product',exact=True).click()
    page.get_by_label('Product name',exact=True).fill('Korean collar')
    page.get_by_label('Weight (kg)',exact=True).fill('14.500')
    for name, color in [('Navy '+suffix,'#102844'),('Ivory '+suffix,'#ffffee')]:
        page.get_by_role('button',name='Add colour / fabric',exact=True).click()
        page.get_by_label('Colour / fabric name',exact=True).fill(name)
        page.get_by_label('Colour',exact=True).fill(color)
        if name.startswith('Navy'):
            page.get_by_label('Fabric photos',exact=True).set_input_files(patterns)
        page.get_by_role('button',name='Save fabric',exact=True).click()
        expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('#selected-colors .color-chip')).to_have_count(2)
    expect(page.locator('#selected-colors .fabric-swatch')).to_have_count(2)
    page.get_by_label('Sizes · comma separated',exact=True).fill('S, M, L, XL')
    page.get_by_role('button',name='Update sizes',exact=True).click()
    for size,count in [('S','15'),('M','20'),('L','30'),('XL','5')]:
        page.get_by_label(size+' pieces',exact=True).fill(count)
    expect(page.locator('#product-total')).to_have_text('70')
    page.screenshot(path=str(ART/'production-cutting-editor.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART/'production-cutting-editor-mobile.png'),full_page=True)
    page.get_by_role('button',name='Save product',exact=True).click()
    expect(page.locator('.product-cutting-table tbody tr')).to_have_count(1)
    expect(page.locator('.product-cutting-table')).to_contain_text('70')
    expect(page.locator('.product-cutting-table .color-chip')).to_have_count(2)
    page.screenshot(path=str(ART/'production-cutting-table-mobile.png'),full_page=True)
    page.set_viewport_size({'width':1440,'height':1000})
    page.screenshot(path=str(ART/'production-cutting-table.png'),full_page=True)
    page.get_by_role('link',name='Order',exact=True).click()
    page.get_by_role('button',name='Update',exact=True).click()
    page.get_by_label('Progress',exact=True).select_option('active')
    page.get_by_label('Stage notes',exact=True).fill('Fabric checked')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    page.get_by_role('button',name='Transfer',exact=True).click()
    page.get_by_label('Move work to',exact=True).select_option(str(stages['Stitching']))
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('.production-summary')).to_contain_text('20%')
    page.get_by_role('button',name='Adjust pieces',exact=True).click()
    page.get_by_label('Pieces added / removed',exact=True).fill('-2')
    page.get_by_label('Reason',exact=True).fill('Two damaged seams')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('.quantity-comparison')).to_contain_text('68')
    page.get_by_role('tab',name='3. Printing Pending',exact=True).click()
    page.get_by_role('button',name='Move',exact=True).click()
    page.get_by_label('Position',exact=True).select_option('2')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.get_by_role('tab',name='2. Printing Pending',exact=True)).to_be_visible()
    page.get_by_role('button',name='Manage',exact=True).click()
    page.locator('#dialog').get_by_role('button',name='Add stage',exact=True).click()
    page.get_by_label('Stage name',exact=True).fill('Quality '+suffix)
    page.get_by_label('Position',exact=True).fill('4')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.get_by_role('heading',name='Order stages',exact=True)).to_be_visible()
    page.get_by_role('button',name='Close dialog',exact=True).click()
    expect(page.get_by_role('tab',name='4. Quality '+suffix+' Pending',exact=True)).to_be_visible()

    sc = browser.new_context(viewport={'width':390,'height':844}); sc.add_cookies([cookie(clients[1])])
    sp = sc.new_page(); sp.on('pageerror',lambda e:errors.append(str(e)))
    sp.goto(BASE+f'/#orders/{order_id}',wait_until='networkidle')
    assert sp.locator('[data-page=accounts]').count()==0
    sp.get_by_role('button',name='Add expense',exact=True).click()
    sp.get_by_role('combobox',name='From account',exact=True).fill(bank.name)
    sp.get_by_role('option',name=bank.name,exact=True).click()
    sp.get_by_role('combobox',name='To account',exact=True).fill(supplier.name)
    sp.get_by_role('option',name=supplier.name,exact=True).click()
    sp.get_by_label('Amount (₹)',exact=True).fill('3400')
    sp.get_by_label('Cash / credit',exact=True).select_option('credit')
    sp.get_by_label('Description',exact=True).fill('Fabric and stitching payment')
    sp.screenshot(path=str(ART/'production-staff-expense-mobile.png'),full_page=True)
    sp.get_by_role('button',name='Save payment',exact=True).click()
    expect(sp.locator('#stage-expense-form')).not_to_be_visible()
    expect(sp.locator('.production-expenses')).to_contain_text('₹3,400.00')
    expect(sp.locator('.production-summary')).to_contain_text('Credit recorded')
    pdf = sc.request.get(BASE+f'/export/orders/{order_id}/cutting/')
    assert pdf.status==200; (ART/'production-cutting-book.pdf').write_bytes(pdf.body())
    csv = sc.request.get(BASE+f'/export/orders/{order_id}/cutting/?format=csv')
    assert csv.status==200 and 'Navy' in csv.text()

    page.reload(wait_until='networkidle')
    page.get_by_role('tab',name='5. Costing Pending',exact=True).click()
    page.locator('#costing-selection-form [name=expense]').uncheck()
    page.get_by_role('button',name='Save selection',exact=True).click()
    expect(page.locator('#selected-cost-total')).to_contain_text('₹0.00')
    page.locator('#costing-selection-form [name=expense]').check()
    page.get_by_role('button',name='Save selection',exact=True).click()
    expect(page.locator('#selected-cost-total')).to_contain_text('₹3,400.00')
    page.get_by_role('button',name='Price Korean collar',exact=True).click()
    page.get_by_label('Addition 1 amount',exact=True).fill('20')
    page.get_by_role('button',name='Add staff',exact=True).click()
    page.get_by_label('Commission 1 staff',exact=True).select_option(str(staff.pk))
    page.get_by_label('Commission 1 rate',exact=True).fill('2')
    page.get_by_role('button',name='Save',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('.production-total')).to_contain_text('₹4,896.00')
    page.screenshot(path=str(ART/'production-costing-desktop.png'),full_page=True)
    page.get_by_role('tab',name='6. Billing Pending',exact=True).click()
    page.get_by_role('button',name='Apply bill',exact=True).click()
    page.get_by_label('Bill date',exact=True).fill((today-timedelta(days=3)).isoformat())
    page.get_by_label('Payment due (optional)',exact=True).fill((today-timedelta(days=1)).isoformat())
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('.bill-summary')).to_contain_text('3 days')
    bill_pdf = ctx.request.get(BASE+page.get_by_role('link',name='Download bill',exact=True).get_attribute('href'))
    assert bill_pdf.status==200; (ART/'production-bill.pdf').write_bytes(bill_pdf.body())
    page.get_by_role('button',name='Record receipt',exact=True).click()
    expect(page.get_by_role('combobox',name='From account',exact=True)).to_have_value(customer.name)
    page.get_by_role('combobox',name='To account',exact=True).fill(bank.name)
    page.get_by_role('option',name=bank.name,exact=False).click()
    page.get_by_label('Amount (₹)',exact=True).fill('1000')
    page.get_by_role('button',name='Save transaction',exact=True).click()
    expect(page.locator('.transaction-detail')).to_be_visible()
    page.goto(BASE+f'/#orders/{order_id}')
    page.get_by_role('tab',name='6. Billing Complete',exact=True).click()
    expect(page.locator('.bill-summary')).to_contain_text('₹3,896.00')
    page.screenshot(path=str(ART/'production-bill-desktop.png'),full_page=True)
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART/'production-bill-mobile.png'),full_page=True)
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.screenshot(path=str(ART/'production-bill-mobile-dark.png'),full_page=True)
    sp.goto(BASE+'/#transactions',wait_until='networkidle')
    sp.reload(wait_until='networkidle')
    expect(sp.get_by_role('heading',name='Commission earned',exact=True)).to_be_visible()
    expect(sp.locator('#main')).to_contain_text('₹136.00')
    page.set_viewport_size({'width':1440,'height':1000})
    page.goto(BASE+'/#transactions',wait_until='networkidle')
    page.evaluate("document.documentElement.dataset.theme='light'")
    expect(page.locator('.daybook-table')).to_be_visible()
    page.get_by_label('Search',exact=True).fill(suffix)
    page.screenshot(path=str(ART/'daybook-desktop.png'),full_page=True)
    page.get_by_role('link',name='Payment',exact=True).click()
    page.get_by_label('Amount (₹)',exact=True).fill('25.50')
    for label,value in [('From account',bank.name),('To account',supplier.name)]:
        page.get_by_role('combobox',name=label,exact=True).fill(value)
        page.get_by_role('option',name=value,exact=False).click()
    page.get_by_label('Description',exact=True).fill('Daybook travel '+suffix)
    page.get_by_role('button',name='Add tag',exact=True).click()
    page.get_by_label('Tag name',exact=True).fill('Travel '+suffix)
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.get_by_label('Amount (₹)',exact=True)).to_have_value('25.50')
    expect(page.locator('#entry-tags')).to_contain_text('Travel '+suffix)
    page.screenshot(path=str(ART/'daybook-entry.png'),full_page=True)
    page.get_by_role('button',name='Save transaction',exact=True).click()
    expect(page.locator('.transaction-detail')).to_contain_text('₹25.50')
    page.get_by_role('link',name='Edit',exact=True).click()
    page.get_by_label('Amount (₹)',exact=True).fill('30.75')
    page.get_by_role('button',name='Save transaction',exact=True).click()
    expect(page.locator('.transaction-detail')).to_contain_text('₹30.75')
    expect(page.locator('.transaction-history')).to_contain_text('Edit history · 1')
    page.get_by_role('button',name='Reverse',exact=True).click()
    page.get_by_label('Reason',exact=True).fill('Duplicate travel')
    page.get_by_role('button',name='Save transaction',exact=True).click()
    expect(page.locator('#dialog')).not_to_be_visible()
    expect(page.locator('.transaction-detail')).to_contain_text('Reversed')
    page.get_by_role('link',name='Daybook',exact=True).click()
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART/'daybook-mobile.png'),full_page=True)
    page.evaluate("document.documentElement.dataset.theme='dark'")
    page.screenshot(path=str(ART/'daybook-mobile-dark.png'),full_page=True)
    daybook_pdf=ctx.request.get(BASE+'/export/daybook/?q='+suffix)
    assert daybook_pdf.status==200
    (ART/'daybook.pdf').write_bytes(daybook_pdf.body())
    page.goto(BASE+f'/#orders/{order_id}')
    page.get_by_role('tab',name='6. Billing Complete',exact=True).click()
    page.get_by_role('link',name='Close bill',exact=True).click()
    page.get_by_label('Write off the remaining',exact=False).check()
    page.locator('#transaction-close-form').get_by_label('Reason',exact=True).fill('Approved adjustment for browser test')
    page.get_by_role('button',name='Close bill',exact=True).click()
    expect(page.locator('.daybook-table')).to_be_visible()
    page.goto(BASE+f'/#orders/{order_id}')
    page.get_by_role('tab',name='6. Billing Complete',exact=True).click()
    expect(page.locator('.bill-summary')).to_contain_text('₹0.00')
    page.get_by_role('link',name='Reopen bill',exact=True).click()
    expect(page.locator('#transaction-close-form')).to_be_visible()
    page.locator('#transaction-close-form').get_by_label('Reason',exact=True).fill('Reopen test bill')
    page.get_by_role('button',name='Reopen bill',exact=True).click()
    expect(page.locator('.daybook-table')).to_be_visible()
    assert not errors, errors
    print('PASS: order-local stages; multiple fabric photos/colours and PDF; staff credit payment; costing selection; quantities, commission, billing and daybook; desktop/mobile/dark; no JS errors.')
    browser.close()
