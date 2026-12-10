from django.conf import settings
from voting.models import Voter
from voting.timer_utils import load_poll_timer


def _build_initials(name):
    parts = [part for part in (name or '').strip().split() if part]
    if not parts:
        return 'US'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def ElectionTitle(request):
    context = {}
    title = "University Election"
    try:
        with open(settings.ELECTION_TITLE_PATH, 'r') as title_file:
            raw_title = title_file.read().strip()
            if raw_title:
                title = raw_title
    except Exception:
        pass

    context['TITLE'] = title
    context['POLL_TIMER'] = load_poll_timer()

    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        if user.user_type == '1':
            display_name = (
                f"{user.last_name} {user.first_name}".strip()
                or "System Administrator"
            )
            context['pending_verifications_count'] = Voter.objects.exclude(
                verification_status=Voter.VERIFICATION_APPROVED
            ).count()
        else:
            display_name = (
                f"{user.first_name} {user.last_name}".strip()
                or user.email
            )
            context['pending_verifications_count'] = 0
        context['nav_user_name'] = display_name
        context['nav_user_initials'] = _build_initials(display_name)
    else:
        context['pending_verifications_count'] = 0
        context['nav_user_name'] = "System Administrator"
        context['nav_user_initials'] = "SA"

    return context
