from decimal import Decimal
from django import forms
from payapp.models.transaction import Transaction


class PaymentForm(forms.ModelForm):
    amount = forms.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0.01'))


class Transaction_form(PaymentForm):
    class Meta:
        model = Transaction
        fields = ['recipient', 'amount']


class Request_form(PaymentForm):
    class Meta:
        model = Transaction
        fields = ['sender', 'amount']
