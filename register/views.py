from django.contrib.auth import authenticate, login, logout
from decimal import Decimal, ROUND_HALF_UP
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.views.decorators.http import require_POST
from django.shortcuts import redirect, render


from .forms import LoginForm, RegistrationForm


def register(request):
    if request.method != 'POST':
        return render(request, 'authenticate/register.html', {'register_form': RegistrationForm()})
    form = RegistrationForm(request.POST)
    if not form.is_valid():
        return redirect('register')
    rate = Decimal(str(form.cleaned_data["currency"].rate))
    if not rate.is_finite() or not 0 < rate < 10**9:
        return HttpResponseBadRequest("Invalid currency rate")
    form.instance.balance = (Decimal(1000) * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    form.save()
    return redirect('login')


@require_POST
def admin_register(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    form = RegistrationForm(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Invalid staff registration")
    form.instance.is_staff = True
    form.save()
    return redirect("profile")


def login_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('profile')
    form = LoginForm()
    return render(request, 'authenticate/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('home')