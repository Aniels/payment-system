"""Run from the repository root with python -m experiments.run."""
import argparse
import json
import math
import platform
import secrets
import socket
import tempfile
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import django
import pgserver
from django.conf import settings
from django.core.management import call_command
from django.db import connection, connections, DatabaseError

from webapps2023 import settings as project


@contextmanager
def sandbox():
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        data = Path(tmp) / "pg"
        password = secrets.token_hex(24)
        pwfile = Path(tmp) / "password"
        pwfile.write_text(password)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        pgserver.initdb(["-U", "lab", "-A", "scram-sha-256", "--pwfile", str(pwfile),
                         "-E", "UTF8", "--no-locale"], data)
        ctl = ["-w"]
        (data / "postgresql.auto.conf").write_text(
            f"listen_addresses = '127.0.0.1'\nport = {port}\n"
            "unix_socket_directories = ''\nmax_connections = 125\n")
        pgserver.pg_ctl(ctl + ["-l", tmp + "/pg.log", "start"], data)
        try:
            project.DATABASES = {"default": {
                "ENGINE": "django.db.backends.postgresql", "NAME": "postgres",
                "HOST": "127.0.0.1", "USER": "lab", "PORT": port, "PASSWORD": password,
                "OPTIONS": {"options": "-c statement_timeout=15000 -c lock_timeout=10000"},
            }}
            settings.configure(**{k: getattr(project, k) for k in dir(project) if k.isupper()})
            django.setup()
            call_command("migrate", interactive=False, verbosity=0)
            call_command("loaddata", "demo_currencies", verbosity=0)
            yield
        finally:
            if settings.configured:
                connections.close_all()
            pgserver.pg_ctl(ctl + ["-m", "fast", "stop"], data)


def run(case, workers, n, seq):
    from register.models import Account
    from payapp.models.transaction import Transaction, PaymentRejected

    pairs = workers if case == "spread" else 1
    funds = n // 2 if case == "overdraw" else n * 2
    users = Account.objects.bulk_create([
        Account(username=f"lab{seq}_{i}", balance=funds,
                currency_id=2 if case == "fx" and i == 1 else 1)
        for i in range(2 * pairs)])
    ids = [u.pk for u in users]
    amounts = Decimal("1.02" if case == "fx" else "1")
    tasks = []
    for i in range(1 if case == "replay" else n):
        a, b = ids[2*(i % pairs):2*(i % pairs)+2]
        if case == "reverse" and i % 2:
            a, b = b, a
        tasks.append(Transaction(sender_id=a, recipient_id=b, amount=amounts, is_request=True))
    Transaction.objects.bulk_create(tasks)
    jobs = [(t.pk, t.sender_id) for t in tasks]
    if case == "replay":
        jobs *= n
    clock = []
    gate = threading.Barrier(workers, action=lambda: clock.append(time.perf_counter()), timeout=45)

    def worker(index):
        samples = []
        try:
            connection.ensure_connection()
            gate.wait()
            for key, payer in jobs[index::workers]:
                start = time.perf_counter()
                try:
                    Transaction(pk=key).execute(payer_id=payer)
                    outcome = "paid"
                except PaymentRejected as exc:
                    outcome = str(exc)
                except DatabaseError as exc:
                    outcome = getattr(exc.__cause__, "sqlstate", None) or type(exc).__name__
                end = time.perf_counter()
                samples.append((key, outcome, (end-start)*1000, end))
            return samples
        finally:
            connection.close()

    with ThreadPoolExecutor(workers) as pool:
        samples = [s for batch in pool.map(worker, range(workers)) for s in batch]
    elapsed = max(s[3] for s in samples) - clock[0]
    times = sorted(s[2] for s in samples)
    results = Counter(s[1] for s in samples)
    expected = Counter(paid=n)
    if case == "overdraw":
        expected = Counter({"paid": funds, "Inactive account or insufficient funds": n-funds})
    if case == "replay":
        expected = Counter({"paid": 1, "Payment unavailable": n-1})

    balances = dict.fromkeys(ids, Decimal(funds))
    paid = [key for key, outcome, *_ in samples if outcome == "paid"]
    rows = Transaction.objects.filter(sender_id__in=ids)
    executed = set(rows.filter(is_executed=True).values_list("pk", flat=True))
    for task in tasks:
        if task.pk in executed:
            balances[task.sender_id] -= amounts
            balances[task.recipient_id] += Decimal("1.28") if case == "fx" else amounts
    actual = dict(Account.objects.filter(pk__in=ids).values_list("pk", "balance"))
    checks = {
        "outcomes": results == expected,
        "unique_commits": len(paid) == len(executed) and set(paid) == executed,
        "row_count": rows.count() == len(tasks),
        "reconciled": balances == actual,
        "nonnegative": min(actual.values()) >= 0,
    }
    return dict(case=case, workers=workers, attempts=n, outcomes=results, checks=checks,
                seconds=round(elapsed, 5), attempts_s=round(n/elapsed, 2),
                commits_s=round(len(paid)/elapsed, 2),
                latency_ms={str(p): round(times[math.ceil(n*p/100)-1], 2) for p in (50, 95, 99)},
                ok=all(checks.values()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    levels = [1, 4] if args.smoke else [1, 8, 32, 100]
    n = 8 if args.smoke else 100
    plan = [(case, w) for w in levels for case in ("spread", "hot")]
    plan += [(case, levels[-1]) for case in ("overdraw", "replay", "reverse", "fx")]
    with args.output.open("x") as out, sandbox():
        metadata = dict(utc=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
                        django=django.get_version(), postgres=connection.pg_version,
                        platform=platform.machine(), repeat=args.repeat, smoke=args.smoke)
        print(json.dumps(metadata))
        print(json.dumps(metadata), file=out, flush=True)
        for r in range(args.repeat):
            for i, (case, w) in enumerate(plan if r % 2 == 0 else reversed(plan)):
                result = run(case, w, n, r*len(plan)+i)
                result["round"] = r+1
                print(json.dumps(result), file=out, flush=True)
                print(json.dumps(result), flush=True)
                if not result["ok"]:
                    raise SystemExit("Check failed. Inspect the last record.")


if __name__ == "__main__":
    main()
