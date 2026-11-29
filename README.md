# Flymen Clothing

A Django money-management workspace for a clothing production company. The first version adapts the account and ledger conventions from the supplied House of HR reference into a minimal black-and-white interface using the supplied Flymen logos.

## Run locally

The project is in this folder; `HOUSE-OF-HR/` remains a reference and has not been modified.

```sh
cd '/Users/humanrobot1/data file/FLYMEN_CLOTHING'
source .venv/bin/activate
python manage.py runserver
```

Open **http://127.0.0.1:8000/**. This Mac uses the private `.env` connection to Neon once configured; sign in with your existing owner or staff login. A new checkout without cloud configuration starts with local SQLite and lets you create the first owner. No default password or business data is committed to this repository. Setup adds two empty company accounts: Business bank and Cash in hand.

The interface uses compact controls, short labels and a minimal owner login. The first owner is a superuser. In **Settings → Owners**, a superuser can create, edit, disable or remove other owner logins. Owners share company records, but keep separate passwords and appearance preferences. Creating staff as a superuser creates a linked financial account and a separate staff login. Staff see their own payments, assigned orders, profile, and calendars; they cannot access company Accounts or owner Settings. `python manage.py createsuperuser` remains available for initial server administration.

For a new checkout:

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## Included in this first version

- Dashboard: cash and bank balances, monthly receipts/payments, daily cash-flow chart, customer receivables, recent transactions and upcoming production.
- Accounts: compact aligned forms, full-row navigation, responsive mobile lists/daybooks, and filtered PDF/CSV exports for the list or an individual account. One searchable Type field with built-in and custom types. Add, rename and remove custom types from Accounts → Types or inside an account form. The styled selector supports keyboard navigation. Existing financial classifications stay intact when custom labels change. Addresses include a fixed +91 phone prefix, six-digit PIN lookup, searchable locality, district/state and manual street address. Opening balances require descriptions; corrections require a reason and appear as non-cash entries in the account daybook and Transactions, without inflating cash flow.
- Transactions: receipts, payments and internal transfers; categories, notes, references, order links, search and date filters; CSV export; reversal with a retained reason and history.
- Orders: an editable order ID (or automatic FL number), name, searchable customer, searchable follow-up staff, created/expected-finishing dates and a note. No quantity is required at creation. Each order has a detail page with a cover, mockups and other attachments (up to 25 MB each). Cutting, Costing and Billing are built-in stages; custom stages can be added and managed, with progress and notes. Detailed cutting output, costing and billing calculations are reserved for the next iteration. Existing priced orders retain their values and payment history. Owners manage orders/files; staff can read only their assigned orders and files.
- Staff: superusers create/edit staff and reset or disable their logins. Creating staff also creates their financial account. Staff can edit their own name/contact details and change their username/password; only admins change salary, role and access. Staff have a separate compact dashboard, assigned orders, own transactions, profile and calendars. Staff lists and individual profiles export to PDF/CSV; staff can export only their own profile. Existing staff without a login can be enabled through Manage staff.
- Calendar: Company/Personal switch with a matching noticeboard. Company is the default for owners and staff. Both can publish company events and notes; staff can edit their own shared posts, and owners can manage company posts. Personal entries are visible only to their author. Company delivery dates respect staff order assignments. Calendar views refresh every 15 seconds while visible, when returning to the tab, or using Refresh; open forms are preserved. Events support edit, complete/reopen, recycle/restore and permanent deletion. Calendar PDF exports contain the month grid and full event details; noticeboards export to PDF/CSV. Exports follow the selected scope.
- Settings: compact panels for Appearance, Your profile, Data & access, Owners (superusers only), Activity and Recycle bin. Company details are not shown.
- Appearance: Light/Dark and Small/Standard/Large settings, saved separately for each user. Size scales controls, spacing and text across the application. Preferences are applied before rendering after reload.
- Boxed profiles: open from the top-bar name/avatar or Settings; edit your name, username and email. Changing your username requires your current password. Password changes preserve the current session and invalidate other sessions.
- Owner management: only superusers can create or manage logins. At least one active owner and one active superuser must remain. Removing a login preserves its business records and activity attribution. Owners cannot remove or disable themselves.
- Activity: delete individual entries or clear all, with confirmation. Financial records are unaffected.
- Recycle bin: restore or permanently delete eligible accounts, staff, events and notes. Deletion attribution shows the acting username. Calendar events and notes retain per-record change history even when Activity is cleared. Accounts with opening balances or financial history stay protected. Empty bin removes only eligible items. Previously archived records appear automatically.
- Session authentication, CSRF protection, server-side validation, atomic writes, stale-tab protection and safe request retries.

The interface is responsive and keeps data in Neon PostgreSQL when configured, or SQLite for local-only development, not browser storage. It makes no external font, analytics or image requests. PIN lookup sends only the public PIN to api.postalpincode.in, caches valid results, and allows manual entry if the provider is unavailable. It automatically runs after a complete PIN; multiple locations require selection, and typed address fields are preserved. PDF generation uses WeasyPrint with local logo data only (no remote asset fetching).

## Money rules

Amounts are validated to two decimal places and calculated using Python `Decimal`. Opening balances are kept separately from subsequent ledger movements.

- A positive company balance is money available. A positive counterparty balance means money receivable / an advance paid; a negative balance means money payable / an advance received.
- A legacy priced order adds its quantity × price to the customer's balance when posted. New orders without pricing do not create a financial charge. Draft/cancelled orders do not post.
- A receipt decreases the source counterparty balance and increases the company balance. Link it to an order to settle that order; unlinked receipts affect only the account.
- A payment decreases the company balance and increases the recipient's balance. An order-linked payment records a production expense, separately from customer receipts.
- Transfers move between company accounts and are excluded from company-wide income/expense totals.
- Reversal removes the original transaction's balance effects while retaining the original entry and reversal reason.
- Order-linked receipts cannot exceed the outstanding amount. Orders with live transactions cannot change customer, be cancelled or return to draft. Their value cannot fall below money already received.
- Staff salary is a reference amount. This version does not automatically accrue payroll, deductions or attendance. Staff payment totals include every payment to that staff account in the selected month.
- Cash-flow reports follow transaction dates. Opening balances and order values are excluded. The available balance and customer balances are current totals across all dates, including accounts in the recycle bin.

This is one shared company workspace: every signed-in owner has access to the same business records. Owner-management controls are reserved for superusers. Purchases/bills, GST invoices, payroll accruals and inventory are outside this version. Existing House of HR records are not imported automatically.

## Optional demo data

Only run this if you want **fictional** examples. It refuses an already populated workspace and does not create a login.

```sh
python manage.py seed_demo
```

For a separate demo database, use `FLYMEN_ENV_FILE='' DATABASE_URL='' MEDIA_BACKEND=local FLYMEN_DATABASE=/absolute/path/demo.sqlite3` on **each** command (`migrate`, `seed_demo`, `runserver`). This keeps real records separate.

## Backups

Settings → Download backup exports company records as a Django JSON fixture. It excludes login users, personal calendars/notes and their private history, appearance preferences, password hashes, sessions, runtime secrets and retry receipts. Staff login links and event authorship links are cleared in the fixture; attribution names remain. After restoring, a superuser can recreate staff credentials from Staff → Manage staff. Order-file metadata is included, but uploaded bytes are not. Keep the storage bucket backup separately. This is a company-record export, not a complete database/login backup.

Restore into a **new, empty database**, keeping the original file intact:

```sh
export FLYMEN_ENV_FILE='' DATABASE_URL='' MEDIA_BACKEND=local
export FLYMEN_DATABASE="$PWD/restored.sqlite3"
python manage.py migrate
python manage.py loaddata /absolute/path/flymen-backup-YYYY-MM-DD.json
python manage.py createsuperuser
python manage.py runserver
```

Close this shell to return to the normal `.env` configuration. Do not load a fixture over an existing business database. For local SQLite, stop the server before copying `db.sqlite3`, the private uploads and the secret key. For Neon, use PostgreSQL/Neon backups plus a separate storage-bucket backup. See [deployment instructions](DEPLOYMENT.md).

## Verification

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test studio
```

For automated PDF tests, install `requirements-dev.txt`. `studio/tests/browser_orders.py` is an optional Chrome/Playwright workflow check against the separate `/private/tmp/flymen-ui-qa.sqlite3` database on port 8001; it creates only fictional QA records. It must not be pointed at your business database.

If an owner forgets their password, run `python manage.py changepassword YOUR_USERNAME` from this project’s virtual environment. This updates the login without deleting records.

## Project layout

- `flymen/`: Django configuration, routes and server entry points.
- `studio/models.py`, `forms.py`, `services.py`, `views.py`: business records, validation, derived balances and authenticated actions.
- `studio/static/studio/`: local CSS, JavaScript and original PNG logos.
- `studio/templates/studio/`: workspace and login/setup templates.
- `studio/tests/`: ledger, authentication, workflow, concurrency and export regression tests.

The project uses the [Django 5.2 LTS series](https://docs.djangoproject.com/en/5.2/releases/5.2/). The supported release range is in `requirements.txt`.

## Deploy on Render

See [DEPLOYMENT.md](DEPLOYMENT.md) for the Docker/Free deployment steps, private environment variables, the one-time local-to-Neon import, storage verification and password recovery. `render.yaml` also supports a Render Blueprint. Secrets, local data, backups, uploads and the House of HR reference are excluded from Git and Docker.

The app loads `.env` automatically; choose another private file with `FLYMEN_ENV_FILE`. Existing shell variables take priority. Automated Django tests use isolated SQLite/local storage even if `.env` points to Neon.
