from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .froms import Request_form, Transaction_form
from .models.transaction import PaymentRejected, Transaction


@login_required
@require_POST
def transfer(request):
    form = Transaction_form(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Invalid payment")
    form.instance.sender = request.user
    try:
        with transaction.atomic():
            form.save().execute(payer_id=request.user.pk)
    except PaymentRejected as exc:
        return HttpResponseBadRequest(str(exc))
    return redirect("profile")


@login_required
@require_POST
def require_transfer(request):
    form = Request_form(request.POST)
    if not form.is_valid() or form.instance.sender_id == request.user.pk:
        return HttpResponseBadRequest("Invalid request")
    form.instance.recipient = request.user
    form.instance.is_request = True
    form.save()
    return redirect("profile")


@login_required
@require_POST
def execute_requirement(request):
    key = request.POST.get("require_pk", "")
    if not key.isascii() or not key.isdecimal() or len(key) > 18:
        return HttpResponseBadRequest("Invalid request ID")
    payment = get_object_or_404(
        Transaction, pk=key, sender=request.user, is_request=True, is_executed=False
    )
    try:
        payment.execute(payer_id=request.user.pk)
    except PaymentRejected as exc:
        return HttpResponseBadRequest(str(exc))
    return redirect("profile")
