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
- Customer activity shows billed orders, all-time pieces, pieces billed this calendar month and current production quantities. The month uses the bill date in India. Reversed bills drop out of the totals. Posted legacy charges use their order date.
- Use Accounts for compact aligned forms, full-row navigation, responsive mobile lists/daybooks, and filtered PDF/CSV exports for the list or an individual account. One searchable Type field with built-in and custom types. Add, rename and remove custom types from Accounts → Types or inside an account form. The styled selector supports keyboard navigation. Existing financial classifications stay intact when custom labels change. Addresses include a fixed +91 phone prefix, six-digit PIN lookup, searchable locality, district/state and manual street address. Opening balances require descriptions; corrections require a reason and appear as non-cash entries in the account daybook and Transactions, without inflating cash flow.
- Transactions shows separate receipts, payments, credit and net cash totals for the selected entries. Use the quick filters or expand **Filters** to narrow the daybook. It includes current company balances, searchable accounts, month/date/time/type/tag/status filters, and filtered PDF/CSV exports. Separate receipt/payment pages show posting-balance previews. Owners can edit with retained history, reverse with a reason, manage reusable tags and their balance rules, close/reopen bills, optionally write off pending amounts, and clear selected daybook entries without changing financial balances.
- Orders: an editable order ID (or automatic FL number), name, searchable customer, searchable follow-up staff, created/expected-finishing dates and a note. No quantity is required at creation. Each order has a detail page with a cover, mockups and other attachments (up to 25 MB each). Each new order starts with Cutting, Costing and Billing. Stages belong to that order; add any extra steps such as Stitching, Printing or Quality check only where needed. Cutting, Costing and Billing retain their dedicated functions. Stages can be renamed, moved to any position, inserted, completed or transferred, with notes and a completed-stage percentage. Remove unused stages without affecting another order. A separate cutting-book page has one row per product, editable size quantities and weights, and multiple searchable named colour swatches and patterned fabric photos. A fabric can contain a colour, up to eight photos, or both. Owners manage the shared fabric palette; assigned staff can add colours and fabric photos while working on their order. Export the product table to PDF/CSV. Stage payments and quantity changes feed costing; owners add profit/other additions and staff commissions, then apply the customer bill. Existing priced orders retain their values and payment history. Owners manage orders/files and billing; assigned follow-up staff can update stages, cutting books and quantities, and record actual expense payments. Staff cannot manage prices, apply bills, reverse payments, or view account balances.
- Open **Staff → View details** to see contact details, salary, payments for the selected month, account balance and assignments. Export the profile as PDF or CSV. Staff logins can export only their own details.
- Superusers create/edit staff and reset or disable their logins. Creating staff also creates their financial account. Staff can edit their own name/contact details and change their username/password; only admins change salary, role and access. Staff have a separate compact dashboard, assigned orders, own transactions, profile and calendars. Staff lists and individual profiles export to PDF/CSV; staff can export only their own profile. Existing staff without a login can be enabled through Manage staff.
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
- Receipts and payments support any two different active accounts. By default the sender decreases and the receiver increases. Link customer receipts to an order to settle its bill; unlinked receipts affect only the accounts.
- Cash stage expenses are payments between two active accounts. Credit is a separate non-cash payable: it has only a To account, reduces that counterparty balance by the amount owed, and leaves cash/bank balances unchanged. Credit totals show recorded credit expenses; later payments to the counterparty settle its account balance. Order-linked payments record production costs separately from customer receipts. Tag rules can skip either or both account effects on other postings; each transaction saves its rules so later tag edits/deletion cannot change past balances. Cash-flow columns classify the recorded receipt/payment amount; account balances respect the saved tag rules.
- Transfers move between company accounts and are excluded from company-wide income/expense totals.
- Reversal removes the original transaction's balance effects while retaining the entry and reason. Editing replaces the effects once and saves the prior values in edit history. Clearing selected entries hides them from the daybook, preserves financial effects and prevents subsequent edits/reversals of those cleared transactions.
- Order-linked receipts cannot exceed the outstanding amount. Orders with live transactions cannot change customer, be cancelled or return to draft. Their value cannot fall below money already received.
- Staff salary is a reference amount. This version does not automatically accrue payroll, deductions or attendance. Staff payment totals include every payment to that staff account in the selected month.
- Cash-flow reports follow transaction dates. Opening balances and order values are excluded. The available balance and customer balances are current totals across all dates, including accounts in the recycle bin.

This is one shared company workspace: every signed-in owner has access to the same business records. Owner-management controls are reserved for superusers. Supplier purchase invoices, GST invoices, payroll accruals and inventory are outside this version. Existing House of HR records are not imported automatically.

## Production workflow

- **Order list** groups orders by production status. Billed orders leave active work and delivery calendars. Owners can filter by payment due or closed. Assigned staff see completed production without customer billing details.
- **Order progress:** the expected date shows days remaining or overdue. Owners see progress across all stages. Staff see progress across their visible stages only. Costing and Billing are private to owners, including renamed stages, transfers, stage notes, expense details and bill exports. Staff still see their own earned commissions. Every stage name, position and state belongs to its order. New orders receive only the three built-in functions; no shared catalogue controls order workflows. Existing orders keep their previous stages and progress. Built-in functions can be removed while unused and re-added; stages with production history or notes stay protected.
- **Cutting:** open the order’s separate cutting book. Each table row is a product with kilograms, a note, and pieces in custom size columns. Select multiple colours/fabrics from the searchable palette or add a name, square colour swatch and optional pattern photos. Owners can rename, recolour, remove or restore palette entries; existing products retain removed colours. Add a colour through a square picker, upload multiple fabric photos, or combine both. Photos are validated, resized to a maximum 1600 pixels, stored privately and available to authenticated workspace users. PDF exports embed the photos; CSV exports include their authenticated links. Weight can be adjusted with a reason. PDF/CSV exports use the same product-row table. Existing fabric-row data is preserved and summed per product; editing a legacy product consolidates its quantities into a product row. Previously unconfigured colour swatches start grey and can be edited.
- **Stage work:** owners and assigned follow-up staff can record notes, transfer work, complete stages, and add or remove pieces with a reason. Record quantity changes and new expenses on Cutting or custom production stages. Costing and Billing do not accept new adjustments or expenses. Earlier entries still count toward the order. The UI compares expected, incoming, changed and outgoing quantities. Reversals keep the original quantity history; no stage can have a negative piece count.
- **Expenses:** Travel and Other expenses use the same searchable account selectors as Transactions. Each stage opens an expense page with date, time, Cash/Credit, amount, description and product allocation. Cash uses From/To; Credit uses To only and records money owed. The reference/UTR input has been removed. The order overview shows total expenses, cash and credit separately. These totals exclude reversed entries and include expenses left out of costing. Credit is excluded from cash flow. Both owners and assigned follow-up staff can add them. Staff receive only the account names/IDs needed for that selector, not account balances or the Accounts page. Owners can reverse payments with a reason. Every payment keeps its stage, product allocation and author.
- **Costing:** the owner selects which order payments to include; all start selected. Excluded payments remain in the ledger and order credit/cash totals. Selection changes do not change account balances. Applied bills lock the selection and retain their expense IDs and pricing snapshot. Direct expenses stay linked to the product for cost tracking. Every product sells at one order rate. The calculation divides selected expenses plus additions and commissions by all final pieces. If a product loses all its pieces, its selected costs are spread over the remaining pieces. The rate displays up to four decimal places. Each line uses the unrounded rate and reconciles to the exact order total in paise. Set profit/addition rates and staff commission rates once for the whole order. Each rate multiplies every product’s final quantity: 45 + 50 pieces at ₹2 commission gives ₹190. New products and quantity adjustments use the same rates. Existing per-product draft additions remain until order-wide rates are saved; saving replaces them for that order. Issued bill snapshots remain fixed.
- **Manual selling price:** owners can use **Edit price** in Costing or the bill preview to set a single rupee price per piece. It stays fixed as quantities, expenses and commissions change. The bill total is the manual price times final pieces. **Use calculated price** and save to switch back. A manual price leaves staff commission rates unchanged. Applying a bill locks the price.
- **Apply bill** posts the customer charge and staff commissions, closes production and opens the order report. Use **Export report** for an internal PDF with costs, credit, receipts and outstanding amounts. Use **Download bill** for the customer invoice. Link receipts to this order to reduce its balance. The order shows **Closed** when linked receipts cover the bill in full.
- **Bill closing:** close without a write-off to keep pending money on the customer account, or write off the remaining balance with a reason. Reopen to restore the written-off amount. Closed bills must be reopened before recording/editing/reversing their receipts. Closing/reopening remains in the non-cash journal.
- **Corrections:** an applied bill locks cutting quantities and pricing. Owners can reverse it with a reason after reversing linked receipts. Earlier invoices and commission entries remain in history. The original invoice retains its prices when a payment is reversed. Settle earned commissions through ordinary payments to the staff account; do not also enter the same commission as a new production expense.
- **Delete cutting book** on an unbilled order removes its products, piece changes and manual selling price after an owner confirms the order ID. Expenses remain on the order.
- **Delete order** requires the exact order ID and a reason. For an unbilled order, delete its cutting book first and clear or reverse any live transactions. Clearing hides a daybook entry and keeps the balance effect. Reverse incorrect postings instead. For a billed order, collect the entire balance first. Writing off a balance does not count as payment.
- **Recycle bin** lets owners restore orders or permanently delete them individually with a second ID confirmation and reason. Empty bin skips orders. Permanent deletion removes production data and attachments after a successful save. The ledger retains the order reference, bills, commissions and transactions as read-only financial history. Migration `0017` adds these references.

Existing previously priced orders retain their financial history. Migration `0009` turns their posted amount into a bill without adding a second customer charge. Stored login passwords are unaffected.

Settings → Appearance includes Blue, Emerald, Violet, Amber, Rose and Neutral colour palettes, alongside light/dark mode and size. Staff can choose these in their profile. Colours apply to navigation, buttons, panel headers, calendar selection and summary cards; red/green status meanings remain distinct.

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

For automated PDF tests, install `requirements-dev.txt`. `studio/tests/browser_production.py` is an optional Chrome/Playwright workflow check against the separate `/private/tmp/flymen-ui-qa.sqlite3` database on port 8001; it creates only fictional QA records. It must not be pointed at your business database.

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

Credit conversion migration `0015` changes earlier Credit-labelled payments into one-account payables, including reversed entries. Original sources, flags and posting previews are retained in transaction edit history. Active former From-account deductions are removed; the To account records the amount owed. Applied bills and costing amounts are preserved. Back up the database before applying; rollback with credit data requires restoring the backup.
