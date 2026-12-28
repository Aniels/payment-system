from decimal import Decimal, ROUND_HALF_UP
from math import isfinite

from django.db import models
from register.models import Account
from django.db import transaction


class Transaction(models.Model):
    sender = models.ForeignKey(Account, on_delete=models.DO_NOTHING, related_name='sender')
    recipient = models.ForeignKey(Account, on_delete=models.DO_NOTHING, related_name='receiver')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    time_stamp = models.DateTimeField(auto_now=True, null=True)
    is_executed = models.BooleanField(default=False)
    is_request = models.BooleanField(default=False)

    @transaction.atomic
    def execute(self, *, payer_id):
        # Claim once before reading balances. Any rejection rolls back the claim.
        claimed = Transaction.objects.filter(
            pk=self.pk, sender_id=payer_id, is_executed=False,
        ).update(is_executed=True)
        if not claimed:
            raise PaymentRejected("Payment unavailable")
        self.refresh_from_db()
        if self.amount <= 0 or self.sender_id == self.recipient_id:
            raise PaymentRejected("Invalid payment")

        accounts = Account.objects.select_for_update().filter(
            pk__in=[self.sender_id, self.recipient_id]
        ).order_by("pk")
        locked = {account.pk: account for account in accounts}
        sender, recipient = locked[self.sender_id], locked[self.recipient_id]
        if not sender.is_active or not recipient.is_active or sender.balance < self.amount:
            raise PaymentRejected("Inactive account or insufficient funds")

        credit = self.amount
        if sender.currency_id != recipient.currency_id:
            source, target = sender.currency.rate, recipient.currency.rate
            if not all(isfinite(rate) and rate > 0 for rate in (source, target)):
                raise PaymentRejected("Invalid exchange rate")
            credit = credit * Decimal(str(target)) / Decimal(str(source))
        if credit >= 10**12:
            raise PaymentRejected("Payment too large")
        credit = credit.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if credit <= 0 or recipient.balance + credit >= 10**12:
            raise PaymentRejected("Amount outside supported range")

        sender.balance -= self.amount
        recipient.balance += credit
        sender.save(update_fields=["balance"])
        recipient.save(update_fields=["balance"])
        self.save(update_fields=["time_stamp"])


class PaymentRejected(Exception):
    pass
