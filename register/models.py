from django.contrib.auth.models import AbstractUser


from django.db import models


from payapp.models.currency import Currency

from .managers import CustomUserManager


class Account(AbstractUser):
    currency = models.ForeignKey(
        Currency, on_delete=models.DO_NOTHING, related_name='account_currency', default=1
    )
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=1000)
    objects = CustomUserManager()

    def __str__(self):
        return self.get_username()

