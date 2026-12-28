from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from register.models import Account
from .models.currency import Currency
from .models.transaction import PaymentRejected, Transaction


class PaymentTests(TestCase):
    fixtures = ["demo_currencies"]

    def setUp(self):
        self.payer = Account.objects.create(username="payer", balance=10)
        self.payee = Account.objects.create(username="payee", balance=0)
        self.client.force_login(self.payer)

    def balances(self):
        return list(Account.objects.order_by("pk").values_list("balance", flat=True))

    def payment(self, **kwargs):
        return Transaction.objects.create(sender=self.payer, recipient=self.payee, **kwargs)

    def test_full_balance(self):
        response = self.client.post(reverse("transfer"), {"amount": "10", "recipient": self.payee.pk})
        self.assertRedirects(response, reverse("profile"))
        self.assertEqual(self.balances(), [0, 10])
        self.assertTrue(Transaction.objects.get().is_executed)

    def test_invalid_payments_leave_no_records(self):
        for amount in ["0", "-1", "0.001", "10.01", "NaN", "Infinity"]:
            with self.subTest(amount=amount):
                response = self.client.post(reverse("transfer"), {"amount": amount, "recipient": self.payee.pk})
                self.assertEqual(response.status_code, 400)
        self.client.post(reverse("transfer"), {"amount": 1, "recipient": self.payer.pk})
        self.assertFalse(Transaction.objects.exists())
        self.assertEqual(self.balances(), [10, 0])

    def test_request_requires_payer_and_executes_once(self):
        self.client.force_login(self.payee)
        self.client.post(reverse("require_transfer"), {"sender": self.payer.pk, "amount": 3})
        payment = Transaction.objects.get()
        url = reverse("execute_requirement")
        data = {"require_pk": payment.pk}
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.client.force_login(self.payer)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {}).status_code, 400)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, data).status_code, 404)
        with self.assertRaises(PaymentRejected):
            payment.execute(payer_id=self.payer.pk)
        self.assertEqual(self.balances(), [7, 3])

    def test_direct_payment_cannot_be_approved_as_request(self):
        payment = self.payment(amount=5)
        response = self.client.post(reverse("execute_requirement"), {"require_pk": payment.pk})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.balances(), [10, 0])

    def test_failed_request_stays_pending(self):
        payment = self.payment(amount=11, is_request=True)
        with self.assertRaises(PaymentRejected):
            payment.execute(payer_id=self.payer.pk)
        payment.refresh_from_db()
        self.assertFalse(payment.is_executed)
        self.assertEqual(self.balances(), [10, 0])

    def test_credit_failure_rolls_back_debit(self):
        payment = self.payment(amount=5, is_request=True)
        original = Account.save

        def fail_credit(account, **kwargs):
            if account.pk == self.payee.pk:
                raise RuntimeError("credit failed")
            original(account, **kwargs)

        with patch.object(Account, "save", fail_credit), self.assertRaises(RuntimeError):
            payment.execute(payer_id=self.payer.pk)
        self.assertEqual(self.balances(), [10, 0])
        self.assertFalse(Transaction.objects.get().is_executed)

    def test_fx_rounds_half_up(self):
        Account.objects.filter(pk=self.payee.pk).update(currency_id=2)
        self.payment(amount="1.02").execute(payer_id=self.payer.pk)
        self.assertEqual(self.balances(), [Decimal("8.98"), Decimal("1.28")])

    def test_invalid_rate_rolls_back(self):
        Account.objects.filter(pk=self.payee.pk).update(currency_id=2)
        Currency.objects.filter(pk=2).update(rate=0)
        with self.assertRaises(PaymentRejected):
            self.payment(amount=1).execute(payer_id=self.payer.pk)
        self.assertEqual(self.balances(), [10, 0])

    def test_staff_registration_and_rate_permissions(self):
        for anonymous in (False, True):
            if anonymous:
                self.client.logout()
            self.assertEqual(self.client.post(reverse("admin_register")).status_code, 403)
            self.assertEqual(self.client.post("/api/create/").status_code, 403)
            self.assertEqual(self.client.delete("/api/delete/2").status_code, 403)
            self.assertEqual(self.client.patch("/api/update/2/").status_code, 403)

    def test_staff_cannot_set_zero_rate(self):
        self.payer.is_staff = True
        self.payer.save()
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        response = self.client.patch("/api/update/2/", {"rate": 0}, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_register_with_demo_currency(self):
        self.client.logout()
        response = self.client.post(reverse("register"), {
            "username": "new", "currency": 2, "password1": "Sample-Only-9428!",
        })
        self.assertRedirects(response, reverse("login"))
        self.assertEqual(Account.objects.get(username="new").balance, 1250)
