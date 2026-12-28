# PayPulse

A Django wallet simulator for exploring transfer integrity, payment requests and currency conversion. All funds and rates are fictional. Use disposable accounts only.

## Run locally

With Python 3.12, from the repository root (bash):

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py loaddata demo_currencies
python manage.py runserver
```

On PowerShell, activate with `.\.venv\Scripts\Activate.ps1` and set `$env:DJANGO_DEBUG = "1"`. Without DJANGO_SECRET_KEY the development key changes on restart, invalidating sessions. Keep debug local.

Open [PayPulse](http://127.0.0.1:8000/webapps2023/). Register Alice in GBP and Bob in USD. Use separate browser profiles. As Bob, request 10 from Alice. Sign in as Alice and approve it. Alice should have £990 and Bob $1,262.50. Refresh Alice's profile to verify the request disappeared. To manage currencies, run `python manage.py createsuperuser` after loading the fixture.

## Transfer contract

- Amounts are in the payer's currency, positive and limited to two decimal places. A transfer may spend the entire balance.
- A request reserves no funds. Only its designated payer can approve it. The execution path conditionally marks a pending row executed inside a database transaction, then reads both accounts in primary key order. A failed debit or credit rolls back the entire transaction, including the execution flag.
- Credit = debit × target rate / source rate at execution, rounded half up to cents. Rates are units per GBP. The demo uses GBP 1 and USD 1.25. Only staff may write rates via REST. Only superusers can create staff via the registration endpoint.
- A replayed approval returns 404 once settled. Invalid amounts or insufficient funds return 400. Two separate direct transfer submissions create two independent payments.

## Verify

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test payapp -v 2
```

Tests include an injected credit failure after debit, stale approval replay, authorization checks and FX rounding. SQLite tests do not establish concurrent correctness on a production database.

## Data and deployment boundaries

The app starts with a new local.sqlite3. Load demo currencies only on a fresh database. Never load the historical db.webapps into a public service. For legacy data, back up first and audit fractional cents, limits, balances and pending requests before applying the decimal migrations to a copy. Compare totals per currency afterward. Previously committed keys must be rotated wherever reused.

Before considering real funds, add direct-transfer idempotency keys, immutable double-entry postings with FX snapshots, reconciliation, and concurrency tests against PostgreSQL. SQLite lacks row-level locks and can return busy errors. Rates still use floating-point storage. The demo grants funds on registration and provides no external settlement.

## PostgreSQL concurrency lab

[Run the isolated experiment](experiments/README.md) · [Local measurements](experiments/results.md) · [Raw JSONL](experiments/local.jsonl)

The lab measures approval settlement under contention, including duplicate approvals, insufficient funds and opposing transfers. No Azure credentials or existing database are needed.
