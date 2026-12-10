from django.utils.deprecation import MiddlewareMixin
from django.urls import reverse
from django.shortcuts import redirect
from django.contrib import messages


class AccountCheckMiddleWare(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        modulename = view_func.__module__
        user = request.user
        url_name = getattr(request.resolver_match, 'url_name', None)

        if url_name == 'verify_email':
            return None

        if user.is_authenticated:
            if user.user_type == '1':  # Admin
                if modulename == 'voting.views':
                    if request.path == reverse('fetch_ballot'):
                        pass
                    else:
                        messages.error(
                            request, "You do not have access to this resource")
                        return redirect(reverse('adminDashboard'))
            elif user.user_type == '2':  # Voter
                if modulename == 'administrator.views':
                    messages.error(
                        request, "You do not have access to this resource")
                    return redirect(reverse('voterDashboard'))
            else:
                return redirect(reverse('account_login'))
        else:
            if (
                request.path == reverse('account_login')
                or request.path == reverse('account_register')
                or modulename == 'django.contrib.auth.views'
            ):
                pass
            elif modulename == 'administrator.views' or modulename == 'voting.views':
                messages.error(
                    request, "You need to be logged in to perform this operation")
                return redirect(reverse('account_login'))
            else:
                return redirect(reverse('account_login'))
