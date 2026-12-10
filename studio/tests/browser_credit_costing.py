"""Isolated browser check. Run only against the credit QA database on port 8001."""
import os
import sys
import secrets
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.update(DJANGO_SETTINGS_MODULE='flymen.settings', FLYMEN_ENV_FILE='', DATABASE_URL='',
    MEDIA_BACKEND='local', FLYMEN_DATABASE='/private/tmp/flymen-credit-qa.sqlite3',
    FLYMEN_MEDIA_ROOT='/private/tmp/flymen-credit-uploads', DJANGO_DEBUG='1')
import django
django.setup()
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone
from studio.models import Account, Staff, Order, CuttingBook, Workspace
from studio.orders import seed_stages
from playwright.sync_api import sync_playwright, expect

suffix = secrets.token_hex(3)
owner = get_user_model().objects.create_superuser('credit_owner_' + suffix, password=secrets.token_urlsafe(24))
bank = Account.objects.create(name='QA Bank ' + suffix, kind='company', opening_balance=1000)
supplier = Account.objects.create(name='QA Supplier ' + suffix, kind='supplier')
customer = Account.objects.create(name='QA Buyer ' + suffix, kind='customer')
staff = Staff.objects.create(account=Account.objects.create(name='QA Staff ' + suffix, kind='staff'), role='Follow-up')
order = Order.objects.create(title='95 pieces ' + suffix, customer=customer, due_on=timezone.localdate(), pricing_mode='production')
seed_stages(order, owner)
stage_id = order.stages.get(code='cutting').pk
for name, count in [('T-shirt A', 45), ('T-shirt B', 50)]:
    CuttingBook.objects.create(order=order, name=name, sizes=['M'], rows=[{'color': 'Product', 'weight': '1', 'quantities': {'M': count}}])
Workspace.objects.get_or_create(pk=1)
client = Client(HTTP_HOST='127.0.0.1')
client.force_login(owner)
BASE = 'http://127.0.0.1:8001'
ART = ROOT / 'artifacts'
ART.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path='/Applications/Google Chrome 2.app/Contents/MacOS/Google Chrome')
    context = browser.new_context(viewport={'width': 1440, 'height': 1000}, reduced_motion='reduce')
    context.add_cookies([{'name': 'sessionid', 'value': client.cookies['sessionid'].value, 'domain': '127.0.0.1', 'path': '/'}])
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(BASE + f'/#orders/{order.pk}/expense/{stage_id}', wait_until='networkidle')
    page.get_by_label('Cash / credit', exact=True).select_option('credit')
    expect(page.get_by_role('combobox', name='From account', exact=True)).to_have_count(0)
    expect(page.get_by_label('Reference / UTR', exact=True)).to_have_count(0)
    page.get_by_label('Amount (₹)', exact=True).fill('950')
    page.get_by_role('combobox', name='To account', exact=True).fill(supplier.name)
    page.get_by_role('option', name=supplier.name, exact=True).click()
    page.get_by_label('Description', exact=True).fill('Fabric supplied on credit')
    expect(page.locator('#expense-preview')).to_contain_text('950')
    page.screenshot(path=str(ART / 'credit-entry-desktop.png'), full_page=True)
    page.get_by_role('button', name='Save credit', exact=True).click()
    expect(page.get_by_role('tab', name=re.compile('Costing'))).to_be_visible()
    state = page.request.get(BASE + '/api/state/').json()
    accounts = {a['id']: a for a in state['accounts']}
    assert accounts[bank.pk]['balance'] == '1000.00'
    assert accounts[supplier.pk]['balance'] == '-950.00'
    credit = next(t for t in state['transactions'] if t['order'] == order.pk)
    assert credit['kind'] == 'credit' and credit['from_account'] is None
    page.get_by_role('tab', name=re.compile('Costing')).click()
    page.get_by_role('button', name='Profit & commission', exact=True).click()
    page.get_by_label('Addition 1 amount', exact=True).fill('5')
    page.get_by_role('button', name='Add staff', exact=True).click()
    page.get_by_label('Commission 1 staff', exact=True).select_option(str(staff.pk))
    page.get_by_label('Commission 1 rate', exact=True).fill('2')
    expect(page.locator('#cost-rates-preview')).to_contain_text('95 ×')
    expect(page.locator('#cost-rates-preview')).to_contain_text('190')
    page.screenshot(path=str(ART / 'order-wide-costing.png'), full_page=True)
    page.get_by_role('dialog').get_by_role('button', name=re.compile('Save')).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    state = page.request.get(BASE + '/api/state/').json()
    price = next(o for o in state['orders'] if o['id'] == order.pk)['production']['pricing']
    assert price['commission_total'] == '190.00' and price['extras_total'] == '475.00' and price['total'] == '1615.00'
    page.goto(BASE + f'/#transactions/{credit["id"]}/edit', wait_until='networkidle')
    expect(page.get_by_role('combobox', name='From account', exact=True)).to_have_count(0)
    expect(page.get_by_label('Reference / UTR', exact=True)).to_have_count(0)
    page.get_by_label('Type', exact=True).select_option('payment')
    expect(page.get_by_role('combobox', name='From account', exact=True)).to_be_visible()
    page.get_by_label('Type', exact=True).select_option('credit')
    expect(page.get_by_role('combobox', name='From account', exact=True)).to_have_count(0)
    page.get_by_label('Amount (₹)', exact=True).fill('900')
    page.get_by_role('button', name='Save transaction', exact=True).click()
    expect(page.get_by_role('link', name='Edit', exact=True)).to_be_visible()
    assert next(a for a in page.request.get(BASE + '/api/state/').json()['accounts'] if a['id'] == bank.pk)['balance'] == '1000.00'
    page.goto(BASE + '/#settings', wait_until='networkidle')
    for colour in ['Emerald', 'Violet', 'Amber', 'Rose', 'Neutral', 'Blue']:
        page.get_by_role('button', name=colour + ' theme', exact=True).click()
        expect(page.locator('html')).to_have_attribute('data-accent', colour.lower())
    page.get_by_role('button', name='Emerald theme', exact=True).click()
    expect(page.locator('html')).to_have_attribute('data-accent', 'emerald')
    page.screenshot(path=str(ART / 'colour-settings-desktop.png'), full_page=True)
    page.get_by_role('button', name='Dark', exact=True).click()
    expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
    page.reload(wait_until='networkidle')
    expect(page.locator('html')).to_have_attribute('data-accent', 'emerald')
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART / 'colour-settings-dark-mobile.png'), full_page=True)
    page.goto(BASE + '/#transactions/new/credit', wait_until='networkidle')
    expect(page.get_by_role('combobox', name='From account', exact=True)).to_have_count(0)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART / 'credit-entry-dark-mobile.png'), full_page=True)
    assert not errors, errors
    browser.close()
print('PASS: To-only credit and no reference; cash unchanged; 95 × 2 commission and 95 × 5 profit; credit/cash edit; six themes and dark/mobile persistence; no JS errors.')
