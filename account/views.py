from django.contrib import messages
from django.contrib.auth import login, logout
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render, reverse
from django.views.decorators.http import require_POST

from .email_backend import EmailBackend
from .forms import CustomUserForm
from .models import CustomUser
from voting.emails import parse_email_verification_token, send_verification_email
from voting.forms import VoterForm
from voting.models import Voter


def account_login(request):
    if request.user.is_authenticated:
        if request.user.user_type == '1':
            return redirect(reverse("adminDashboard"))
        else:
            return redirect(reverse("voterDashboard"))

    context = {}
    if request.method == 'POST':
        user = EmailBackend.authenticate(
            request,
            username=request.POST.get('email'),
            password=request.POST.get('password'),
        )
        if user is not None:
            login(request, user)
            if user.user_type == '1':
                return redirect(reverse("adminDashboard"))
            else:
                return redirect(reverse("voterDashboard"))
        else:
            messages.error(request, "Invalid details")
            return redirect("/")

    return render(request, "voting/login.html", context)


def account_register(request):
    userForm = CustomUserForm(request.POST or None)
    voterForm = VoterForm(request.POST or None, request.FILES or None)
    context = {
        'form1': userForm,
        'form2': voterForm,
    }
    if request.method == 'POST':
        if userForm.is_valid() and voterForm.is_valid():
            try:
                with transaction.atomic():
                    user = userForm.save(commit=False)
                    voter = voterForm.save(commit=False)
                    voter.admin = user
                    voter.email_verified = False
                    user.save()
                    voter.save()
            except IntegrityError:
                messages.error(
                    request,
                    "A voter with these details or identity documents is already registered.",
                )
                return render(request, "voting/reg.html", context)

            sent, _ = send_verification_email(request, user)
            if sent:
                messages.success(
                    request,
                    "Account created! Check your email inbox to verify your email address before voting.",
                )
            else:
                messages.warning(
                    request,
                    "Account created, but we couldn't send the verification email yet. Sign in to resend it.",
                )
            return redirect(reverse('account_login'))
        else:
            messages.error(request, "Provided data failed validation")
    return render(request, "voting/reg.html", context)


def verify_email(request, token):
    parsed = parse_email_verification_token(token)
    if parsed is None:
        messages.error(
            request,
            "This email verification link is invalid or has expired. Sign in to request a new link.",
        )
        return redirect(reverse('account_login'))

    user_id, email = parsed
    try:
        user = CustomUser.objects.select_related('voter').get(pk=user_id, email__iexact=email)
    except CustomUser.DoesNotExist:
        messages.error(request, "No matching voter account was found for this verification link.")
        return redirect(reverse('account_login'))

    if hasattr(user, 'voter'):
        if not user.voter.email_verified:
            user.voter.email_verified = True
            user.voter.save(update_fields=['email_verified'])
        messages.success(
            request,
            "Your email address has been verified! You will receive your vote confirmation here once you vote.",
        )
    if request.user.is_authenticated:
        return redirect(reverse('voterDashboard') if request.user.user_type == '2' else reverse('adminDashboard'))
    return redirect(reverse('account_login'))


@require_POST
def resend_verification_email(request):
    if not request.user.is_authenticated or not hasattr(request.user, 'voter'):
        return redirect(reverse('account_login'))
    voter = request.user.voter
    if voter.email_verified:
        messages.info(request, "Your email address is already verified.")
        return redirect(reverse('voterDashboard'))

    sent, _ = send_verification_email(request, request.user)
    if sent:
        messages.success(
            request,
            f"A fresh verification link has been sent to {request.user.email}.",
        )
    else:
        messages.error(
            request,
            "Could not deliver the verification email right now. Please check email settings or try again later.",
        )
    return redirect(reverse('voterDashboard'))


def account_logout(request):
    user = request.user
    if user.is_authenticated:
        logout(request)
        messages.success(request, "Thank you for visiting us!")
    else:
        messages.error(
            request, "You need to be logged in to perform this action")

    return redirect(reverse("account_login"))
