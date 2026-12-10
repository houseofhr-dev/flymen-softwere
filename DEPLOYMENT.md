# Deploy Flymen Clothing on Render

Flymen uses Neon PostgreSQL for records and logins, and the private `flyman-media` bucket for order covers, mockups and attachments. Docker includes the libraries and fonts for PDF exports. Credentials belong in environment variables, never in GitHub.

## Deploy from GitHub

1. In Render, choose **New → Web Service** and connect **houseofhr-dev/flymen-softwere**, branch **main**. Authorize Render to access that repository if it does not appear.
2. Choose **Docker**, region **Ohio (US East)**, and instance type **Free**. Ohio keeps the web service near the existing Neon `us-east-2` database/storage.
3. Leave **Root Directory** and **Docker Command** blank. Use **Dockerfile Path: `./Dockerfile`**. Separate build/start commands are unnecessary.
4. Under **Environment → Add from .env**, paste the contents of the private `.env.render` file prepared on your Mac in this project folder. This file is excluded from Git and Docker. Do not paste `.env.example` placeholders.
5. Set **Health Check Path** to `/healthz/`, then choose **Deploy Web Service**.
6. Open the resulting HTTPS URL and sign in with your existing Flymen owner or staff username and password. The imported login hashes are preserved; deployment does not reset passwords.

The startup script applies schema migrations, verifies an active owner, and starts Gunicorn on Render's assigned port. It never reimports the old local database. No Render database or persistent disk is needed.

The repository also contains a `render.yaml` Blueprint with the Free plan selected. For **New → Blueprint**, select the repository and fill in its database/storage secret prompts. The Blueprint generates `DJANGO_SECRET_KEY` automatically; keep that generated key stable after the first deployment.

## Environment

| Variable | Value |
| --- | --- |
| `DJANGO_DEBUG` | `0` |
| `DJANGO_SECRET_KEY` | The generated value in your private environment file, or another long random secret |
| `FLYMEN_ALLOW_SETUP` | `0` |
| `DATABASE_URL` | Your Neon pooled PostgreSQL URL, including SSL and channel-binding parameters |
| `MEDIA_BACKEND` | `s3` |
| `AWS_ENDPOINT_URL_S3` | Your Neon storage HTTPS endpoint, without a backslash before `:` |
| `AWS_ACCESS_KEY_ID` | Your storage key ID |
| `AWS_SECRET_ACCESS_KEY` | Your storage secret |
| `AWS_REGION` | `us-east-2` |
| `AWS_STORAGE_BUCKET_NAME` | `flyman-media` (the actual existing bucket name) |

Render's assigned hostname and HTTPS origin are accepted automatically. For a custom domain, also add its hostname to `DJANGO_ALLOWED_HOSTS` and its complete HTTPS origin to `DJANGO_CSRF_TRUSTED_ORIGINS`, using commas between multiple values.

An entirely new, empty workspace can instead use `APP_ADMIN_USERNAME` and `APP_ADMIN_PASSWORD` for initial owner creation. They are unnecessary after the existing users have been imported. They never change an existing user's password or recreate a renamed owner.

## Local connections and the one-time transfer

The private `.env` configures local commands; `FLYMEN_ENV_FILE=.env.neon` or `.env.render` selects another private file. Once connected to Neon, local edits affect the same workspace as the hosted app. Use a separate Neon branch/bucket or isolated SQLite database for development.

```sh
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py check_services
```

The service check connects to PostgreSQL and uploads, reads and removes one uniquely named temporary storage object.

The initial import is a one-time operation into an **empty** destination:

```sh
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py migrate --noinput
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py import_local_workspace db.sqlite3
# After checking the preview:
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py import_local_workspace db.sqlite3 --apply
```

The command backs up SQLite before transfer, includes users, password hashes, assignments, preferences, personal/company calendars, notices, audit records and financial records, and verifies counts and login hashes. Referenced order files are copied and verified before the database import commits. It refuses to replace a populated destination. Backups are private under `backups/`, outside Git and Docker. Existing browser sessions are not copied, so sign in again after switching.

**Do not rerun the import after deploying.** Normal deploys only apply migrations and retain the existing cloud records. The original `db.sqlite3` remains a local pre-transfer copy and is no longer the active cloud database.

## Verification and password recovery

```sh
.venv/bin/python manage.py test studio
FLYMEN_ENV_FILE=.env.render .venv/bin/python manage.py check --deploy
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py check_services
```

`manage.py test` automatically uses isolated SQLite/local storage; it does not touch Neon. After deployment, check sign-in, Accounts and PDF export, an assigned staff order, Calendar, and an order-file upload/download.

To reset a forgotten owner password from this trusted Mac, with the private Neon environment selected:

```sh
FLYMEN_ENV_FILE=.env.neon .venv/bin/python manage.py changepassword YOUR_USERNAME
```

Enter a new password when prompted. It updates the hosted login without deleting business data. Render Free has no interactive shell, so this local connection is useful for recovery.

## Storage and backups

Keep the bucket private. Files are served through authenticated Django routes: owners can manage files; staff can read files only on orders assigned to them. Files are never written to Render's temporary disk for permanent storage.

Settings → Download backup is a company-record JSON export, not a complete disaster-recovery backup. It excludes users/passwords, personal calendars/notes, and attachment bytes. Keep database backups through Neon/PostgreSQL and back up the storage bucket separately. Preserve the private one-time transfer backup on your Mac.

## Free-plan behavior

Render Free sleeps after 15 minutes without traffic and can take about a minute to wake. Its filesystem is temporary; the Neon database and bucket keep records and uploads outside the web server. Free instance hours are shared across services in the same Render workspace, so running House of HR and Flymen together can exhaust the monthly allowance sooner. Render lists further limits in its free-plan documentation.

References: [Render Docker deployment](https://render.com/docs/docker), [Render Free limits](https://render.com/docs/free), [Render regions](https://render.com/docs/regions), [Neon Django connection](https://neon.com/docs/guides/django), [Neon S3 compatibility](https://neon.com/docs/storage/s3-compatibility).

## Production workflow update

Order deletion adds migration `0014_order_recycle_bin`, applied automatically at startup. Existing orders remain active. Verify Delete order → Recycle bin → Restore on a test order; account balances and existing bills must remain unchanged. Permanent deletion is restricted to unused orders and is excluded from Empty bin.

Deploy the latest `main`. Startup applies migrations `0008` through `0013` automatically. These add production billing, the editable daybook, transaction tags, order-specific stages, cash/credit classification, costing selections and shared fabric photos. Existing stages are copied into order-owned names/functions without removing their history. Existing customer charges are preserved as applied bills; no data import or credential change is needed. Check a product-row cutting-book PDF, multiple colour/photo selection, an assigned staff credit expense, costing inclusion/exclusion, an owner bill, and the daybook receipt/edit flow after deployment. The owner applies/reverses bills; staff can work only on their assigned orders. Tests now include the full production ledger and browser workflow.

## Credit, order rates and colour themes

Deploy `main`; startup applies `0015_credit_payables_order_costing_themes`. Back up first: this intentionally converts earlier Credit-labelled payments to To-only non-cash payables. Original postings are retained in edit history; verify the former From-account refund and the new payable against the backup. Existing bills are unchanged. Check a new Credit entry with no From/reference fields, 95 pieces × ₹2 commission = ₹190, and a saved colour theme in both light/dark modes.
