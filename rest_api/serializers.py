import math
from rest_framework import serializers
from payapp.models.currency import Currency


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = ('id', 'currency_code', 'country', 'rate')

    def validate_rate(self, value):
        if not math.isfinite(value) or not 0 < value < 10**9:
            raise serializers.ValidationError("Invalid rate")
        return value
