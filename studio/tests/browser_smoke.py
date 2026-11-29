"""Manual browser QA against an isolated, seeded database on port 8001."""
from pathlib import Path
import secrets
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'artifacts'
OUTPUT.mkdir(exist_ok=True)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True, executable_path='/Applications/Google Chrome 2.app/Contents/MacOS/Google Chrome')
    page = browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:8001/', wait_until='networkidle')
    if '/setup/' in page.url:
        page.screenshot(path=str(OUTPUT / 'owner-setup.png'))
        password = secrets.token_urlsafe(24)
        page.locator('[name=username]').fill('qa_owner')
        page.locator('[name=password1]').fill(password)
        page.locator('[name=password2]').fill(password)
        page.get_by_role('button', name='Create owner', exact=True).click()
        page.wait_for_url('http://127.0.0.1:8001/')
    else:
        raise RuntimeError('Use a fresh isolated QA database for this script.')
    page.get_by_role('heading', name='Dashboard', exact=True).wait_for()
    page.screenshot(path=str(OUTPUT / 'dashboard-desktop.png'), full_page=True)
    for name in ['accounts', 'transactions', 'orders', 'staff', 'calendar', 'settings']:
        page.locator(f'[data-page="{name}"]').click()
        page.wait_for_timeout(100)
        assert page.locator('#main').inner_text().strip(), name
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name
    page.locator('[data-page="accounts"]').click()
    page.get_by_role('button', name='Add account', exact=True).first.click()
    page.get_by_label('Account name', exact=True).fill('QA Customer')
    page.get_by_label('Opening balance (₹)', exact=True).fill('0.00')
    page.get_by_role('button', name='Save changes', exact=True).click()
    page.locator('dialog').wait_for(state='hidden')
    page.get_by_role('button', name='QA Customer', exact=True).click()
    page.get_by_role('heading', name='QA Customer').wait_for()
    page.get_by_role('button', name='Close dialog').click()
    page.locator('[data-page="orders"]').click()
    page.get_by_role('button', name='Create order', exact=True).first.click()
    page.get_by_label('Order description').fill('QA cotton tees')
    page.get_by_label('Customer', exact=True).select_option(label='QA Customer')
    page.get_by_label('Quantity (pieces)').fill('20')
    page.get_by_label('Price per piece (₹)').fill('125.25')
    today = page.locator('body').get_attribute('data-today')
    page.get_by_label('Delivery date').fill(today)
    page.get_by_role('button', name='Save changes', exact=True).click()
    page.locator('dialog').wait_for(state='hidden')
    page.get_by_role('button', name='QA cotton tees', exact=True).click()
    page.get_by_role('button', name='Record receipt', exact=True).click()
    page.get_by_label('To account', exact=True).select_option(label='Business bank')
    page.get_by_label('Amount (₹)', exact=True).fill('1000.10')
    page.get_by_role('button', name='Save transaction', exact=True).click()
    page.locator('dialog').wait_for(state='hidden')
    page.get_by_role('button', name='QA cotton tees', exact=True).click()
    assert '₹1,504.90' in page.locator('dialog').inner_text()
    page.get_by_role('button', name='Close dialog').click()
    page.locator('[data-page="staff"]').click()
    page.get_by_role('button', name='Add staff', exact=True).click()
    page.get_by_label('Full name').fill('QA Staff')
    page.get_by_label('Role', exact=True).fill('Tailor')
    page.get_by_label('Monthly salary (₹)').fill('22000')
    page.get_by_role('button', name='Save changes', exact=True).click()
    page.locator('dialog').wait_for(state='hidden')
    page.get_by_role('heading', name='QA Staff', exact=True).wait_for()
    page.locator('[data-page="calendar"]').click()
    page.get_by_role('button', name='Add event', exact=True).click()
    page.get_by_label('Event title', exact=True).fill('QA reminder')
    page.get_by_role('button', name='Save changes', exact=True).click()
    page.locator('dialog').wait_for(state='hidden')
    page.get_by_role('button', name='Complete QA reminder', exact=True).click()
    page.get_by_role('button', name='Reopen QA reminder', exact=True).wait_for()
    page.locator('[data-page="transactions"]').click()
    with page.expect_download() as download:
        page.get_by_role('link', name='Export all CSV').click()
    assert download.value.suggested_filename.endswith('.csv')
    page.locator('[data-page="settings"]').click()
    with page.expect_download() as download:
        page.get_by_role('link', name='Download backup').click()
    assert download.value.suggested_filename.endswith('.json')
    page.locator('[data-page="dashboard"]').click()
    page.screenshot(path=str(OUTPUT / 'dashboard-desktop.png'), full_page=True)
    page.set_viewport_size({'width': 390, 'height': 844})
    for name in ['dashboard', 'accounts', 'transactions', 'orders', 'staff', 'calendar', 'settings']:
        page.goto('http://127.0.0.1:8001/#'+name, wait_until='networkidle')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Mobile overflow: '+name
    page.goto('http://127.0.0.1:8001/#dashboard', wait_until='networkidle')
    page.screenshot(path=str(OUTPUT / 'dashboard-mobile.png'), full_page=True)
    page.goto('http://127.0.0.1:8001/#settings', wait_until='networkidle')
    page.get_by_role('button', name='Sign out', exact=True).click()
    page.get_by_role('heading', name='Owner login', exact=True).wait_for()
    page.screenshot(path=str(OUTPUT / 'owner-login-mobile.png'), full_page=True)
    page.set_viewport_size({'width':1440, 'height':1000})
    page.screenshot(path=str(OUTPUT / 'owner-login-desktop.png'), full_page=True)
    page.get_by_label('Username', exact=True).fill('qa_owner')
    page.get_by_label('Password', exact=True).fill(password)
    page.get_by_role('button', name='Sign in', exact=True).click()
    page.get_by_role('heading', name='Dashboard', exact=True).wait_for()
    assert not errors, errors
    print('Browser QA passed: owner setup/login, navigation, accounts, orders, receipts, staff, calendar, exports, and all mobile sections. No JavaScript errors.')
    browser.close()
