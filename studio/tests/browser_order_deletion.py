"""Deletion/restore browser check using only the isolated port-8001 QA database."""
import os
import sys
import secrets
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.update(DJANGO_SETTINGS_MODULE='flymen.settings', FLYMEN_ENV_FILE='', DATABASE_URL='',
                  MEDIA_BACKEND='local', FLYMEN_DATABASE='/private/tmp/flymen-delete-qa.sqlite3',
                  FLYMEN_MEDIA_ROOT='/private/tmp/flymen-delete-uploads', DJANGO_DEBUG='1')
import django
django.setup()
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone
from studio.models import Account, Order, OrderFile, Transaction, Workspace
from studio.orders import seed_stages
from studio.daybook import balances
from playwright.sync_api import sync_playwright, expect

suffix = secrets.token_hex(3)
owner = get_user_model().objects.create_user('delete_review_' + suffix)
client = Client(HTTP_HOST='127.0.0.1')
client.force_login(owner)
buyer = Account.objects.create(name='QA buyer ' + suffix, kind='customer')
bank = Account.objects.create(name='QA bank ' + suffix, kind='company', opening_balance=1000)
Workspace.objects.get_or_create(pk=1)
orders = []
for label in ('With payment', 'Unused'):
    order = Order.objects.create(title=label + ' ' + suffix, customer=buyer, due_on=timezone.localdate(), pricing_mode='production')
    seed_stages(order, owner)
    orders.append(order)
payment = Transaction.objects.create(order=orders[0], kind='payment', from_account=bank, to_account=buyer, amount=100)
response = client.post(f'/api/orders/{orders[1].pk}/files/', {
    'file': SimpleUploadedFile('sample.txt', b'Only QA data'), 'kind': 'media',
    'revision': Workspace.objects.get(pk=1).revision, 'request_id': str(uuid4())})
assert response.status_code == 200, response.content[:300]
upload_path = Path(OrderFile.objects.get(order=orders[1]).file.path)
before_balances = balances()
BASE = 'http://127.0.0.1:8001'
ART = ROOT / 'artifacts'
ART.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path=os.environ.get('CHROME_PATH', '/Applications/Google Chrome 2.app/Contents/MacOS/Google Chrome'))
    context = browser.new_context(viewport={'width': 1365, 'height': 960}, reduced_motion='reduce')
    context.add_cookies([{'name': 'sessionid', 'value': client.cookies['sessionid'].value, 'domain': '127.0.0.1', 'path': '/'}])
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def delete_order(order):
        page.goto(BASE + f'/#orders/{order.pk}', wait_until='networkidle')
        page.get_by_role('button', name='Delete order', exact=True).click()
        expect(page.get_by_role('dialog')).to_be_visible()
        assert not page.locator('#record-form').evaluate('(f) => f.checkValidity()')
        page.get_by_label('Type order ID', exact=True).fill('Wrong order')
        page.get_by_label('Reason', exact=True).fill('Duplicate order entered')
        assert not page.locator('#record-form').evaluate('(f) => f.checkValidity()')
        page.get_by_label('Type order ID', exact=True).fill(order.number)
        assert page.locator('#record-form').evaluate('(f) => f.checkValidity()')
        page.screenshot(path=str(ART / 'order-delete-confirmation.png'), full_page=True)
        page.get_by_role('button', name='Move to recycle bin', exact=True).click()
        expect(page.get_by_role('dialog')).not_to_be_visible()
        expect(page.locator(f'.order-list-row[href="#orders/{order.pk}"]')).to_have_count(0)

    delete_order(orders[0])
    assert {a['id']: Decimal(a['balance']) for a in page.request.get(BASE + '/api/state/').json()['accounts']} == before_balances
    page.goto(BASE + '/#recycle-bin', wait_until='networkidle')
    protected = page.locator('.bin-item').filter(has_text=orders[0].title)
    expect(protected.locator('[data-action="delete-record"]')).to_be_disabled()
    protected.get_by_role('link').click()
    expect(page.get_by_role('button', name='Restore order', exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='Edit order', exact=True)).to_have_count(0)
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=str(ART / 'order-recycle-mobile.png'), full_page=True)
    page.goto(BASE + f'/#transactions/{payment.pk}/edit', wait_until='networkidle')
    expect(page.locator('#transaction-entry-form')).to_have_count(0)
    expect(page.get_by_role('link', name='Restore order', exact=True)).to_be_visible()
    page.get_by_role('link', name='Restore order', exact=True).click()
    page.get_by_role('button', name='Restore order', exact=True).click()
    expect(page.get_by_role('button', name='Edit order', exact=True)).to_be_visible()
    assert {a['id']: Decimal(a['balance']) for a in page.request.get(BASE + '/api/state/').json()['accounts']} == before_balances
    delete_order(orders[1])
    assert upload_path.exists()
    page.goto(BASE + '/#recycle-bin', wait_until='networkidle')
    unused = page.locator('.bin-item').filter(has_text=orders[1].title)
    unused.locator('[data-action="delete-record"]').click()
    expect(page.get_by_role('dialog')).to_be_visible()
    page.get_by_label('Type order ID', exact=True).fill(orders[1].number)
    page.get_by_label('Reason', exact=True).fill('Remove duplicate permanently')
    page.get_by_role('button', name='Delete permanently', exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    expect(page.locator('.bin-item').filter(has_text=orders[1].title)).to_have_count(0)
    assert orders[1].pk not in {o['id'] for o in page.request.get(BASE + '/api/state/').json()['orders']}
    assert not upload_path.exists()
    assert {a['id']: Decimal(a['balance']) for a in page.request.get(BASE + '/api/state/').json()['accounts']} == before_balances
    assert not errors, errors
    browser.close()
print('PASS: confirmation, recycle/restore, financial protection, read-only transactions, permanent unused deletion and file cleanup; desktop/mobile; no JS errors.')
