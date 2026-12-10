from django.shortcuts import render, redirect, reverse
from django.db import IntegrityError, transaction
from django.utils import timezone
from account.views import account_login
from .models import Position, Candidate, Voter, Votes
from .emails import generate_vote_receipt_code, send_vote_confirmation_email
from .timer_utils import load_poll_timer
from django.http import JsonResponse
from django.utils.html import escape
from django.utils.text import slugify
from django.contrib import messages
from django.conf import settings
from .forms import StudentDocumentsForm
import requests
import json


def _polls_are_open():
    return load_poll_timer()['status'] == 'open'


def _closed_poll_message():
    status = load_poll_timer()['status']
    if status == 'paused':
        return "Voting is temporarily paused by the Electoral Commission. Please check back shortly."
    return "Polls are closed. Voting is no longer permitted."
# Create your views here.


def index(request):
    if not request.user.is_authenticated:
        return account_login(request)
    context = {}
    # return render(request, "voting/login.html", context)


def _format_position_label(name):
    cleaned = (name or '').replace('-', ' ').replace('_', ' ')
    return ' '.join(word.capitalize() for word in cleaned.split())


def _candidate_initials(fullname):
    parts = [part for part in (fullname or '').strip().split() if part]
    if not parts:
        return 'CN'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def generate_ballot(display_controls=False):
    positions = Position.objects.order_by('priority').all()
    total_positions = positions.count()
    output = ""
    num = 1

    for position in positions:
        display_name = escape(_format_position_label(position.name))
        position_name = slugify(position.name)
        candidates = Candidate.objects.filter(position=position)
        candidates_data = ""

        if position.max_vote > 1:
            instruction = f"Select your preferred candidate (max {position.max_vote})"
            input_name = f"{position_name}[]"
        else:
            instruction = "Select one candidate for this position"
            input_name = position_name

        for candidate in candidates:
            safe_fullname = escape(candidate.fullname)
            safe_bio = escape(candidate.bio or "No platform statement provided.")
            initials = escape(_candidate_initials(candidate.fullname))
            photo_url = escape(candidate.photo.url) if candidate.photo else ""
            input_id = f"cand_{position.id}_{candidate.id}"

            if photo_url:
                avatar_html = (
                    f'<img src="{photo_url}" alt="{safe_fullname}" '
                    f'class="h-12 w-12 rounded-full object-cover ring-2 ring-slate-200 shrink-0" '
                    f'onerror="this.style.display=\'none\'; this.nextElementSibling.classList.remove(\'hidden\'); this.nextElementSibling.classList.add(\'flex\');">'
                    f'<span class="hidden h-12 w-12 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-700 ring-2 ring-slate-200">{initials}</span>'
                )
            else:
                avatar_html = (
                    f'<span class="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-700 ring-2 ring-slate-200">{initials}</span>'
                )

            candidates_data += (
                f'<li class="ballot-option">'
                f'<div class="group relative flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E2E8F0] bg-white p-3.5 transition-all hover:border-slate-300 hover:bg-slate-50/70 has-[:checked]:border-[#EAB308] has-[:checked]:bg-amber-50/40 has-[:checked]:ring-2 has-[:checked]:ring-[#EAB308]/25">'
                f'<label for="{input_id}" class="flex min-w-0 flex-1 cursor-pointer items-center gap-3.5">'
                f'<input id="{input_id}" type="radio" value="{candidate.id}" name="{input_name}" '
                f'class="flat-red {position_name} h-4 w-4 shrink-0 cursor-pointer accent-[#EAB308] border-slate-300 text-[#EAB308] focus:ring-[#EAB308]">'
                f'{avatar_html}'
                f'<div class="min-w-0">'
                f'<p class="cname truncate text-sm font-semibold text-slate-900">{safe_fullname}</p>'
                f'<p class="mt-0.5 text-xs text-slate-500">Official nominee</p>'
                f'</div>'
                f'</label>'
                f'<button type="button" class="platform inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 shadow-sm transition-colors hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900" '
                f'data-fullname="{safe_fullname}" data-bio="{safe_bio}">'
                f'<i data-lucide="file-text" class="h-3.5 w-3.5 text-slate-400"></i>'
                f'<span>Platform</span>'
                f'</button>'
                f'</div>'
                f'</li>'
            )

        if not candidates_data:
            candidates_data = (
                '<li class="rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-6 text-center text-xs text-slate-500">'
                'No candidates registered for this position yet.'
                '</li>'
            )

        up_disabled = 'disabled' if position.priority == 1 else ''
        down_disabled = 'disabled' if position.priority == total_positions else ''

        controls_html = ""
        if display_controls:
            controls_html = f"""
            <div class="flex items-center gap-1.5">
              <button type="button" class="moveup inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-slate-600 shadow-sm transition-colors hover:bg-slate-50 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-40" data-id="{position.id}" title="Move position up" {up_disabled}>
                <i data-lucide="arrow-up" class="h-4 w-4"></i>
              </button>
              <button type="button" class="movedown inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-slate-600 shadow-sm transition-colors hover:bg-slate-50 hover:text-slate-900 disabled:cursor-not-allowed disabled:opacity-40" data-id="{position.id}" title="Move position down" {down_disabled}>
                <i data-lucide="arrow-down" class="h-4 w-4"></i>
              </button>
            </div>"""

        output += f"""
        <article class="ballot-position-card mb-5 rounded-[12px] border border-[#E2E8F0] bg-white shadow-card transition-all" id="{position.id}">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-6 py-4">
            <div class="flex min-w-0 items-center gap-3">
              <span class="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#111827] text-xs font-bold text-[#FACC15] tabular-nums">{num}</span>
              <div class="min-w-0">
                <h3 class="font-display text-base font-bold tracking-tight text-slate-900 truncate">{display_name}</h3>
                <p class="text-xs text-slate-500">{instruction}</p>
              </div>
            </div>
            <div class="flex items-center gap-2">
              {controls_html}
              <button type="button" class="reset inline-flex items-center gap-1.5 rounded-lg border border-[#E2E8F0] bg-white px-3 py-1.5 text-xs font-semibold text-slate-600 shadow-sm transition-colors hover:bg-slate-50 hover:text-slate-900" data-desc="{position_name}">
                <i data-lucide="rotate-ccw" class="h-3.5 w-3.5"></i>
                <span>Reset</span>
              </button>
            </div>
          </div>
          <div class="p-6">
            <ul class="space-y-3 list-none p-0 m-0">
              {candidates_data}
            </ul>
          </div>
        </article>"""

        position.priority = num
        position.save()
        num = num + 1

    if not output:
        output = (
            '<div class="rounded-[12px] border border-dashed border-slate-300 bg-white px-6 py-12 text-center shadow-card">'
            '<p class="text-sm font-semibold text-slate-900">No ballot positions available</p>'
            '<p class="mt-1 text-xs text-slate-500">Election positions and candidates will appear here once configured.</p>'
            '</div>'
        )
    return output


def fetch_ballot(request):
    output = generate_ballot(display_controls=True)
    return JsonResponse(output, safe=False)


def generate_otp():
    """Link to this function
    https://www.codespeedy.com/otp-generation-using-random-module-in-python/
    """
    import random as r
    otp = ""
    for i in range(r.randint(5, 8)):
        otp += str(r.randint(1, 9))
    return otp


def dashboard(request):
    user = request.user
    voter = user.voter

    # Voters who already cast their one-time ballot always see their official receipt
    if voter.voted or Votes.objects.filter(voter=voter).exists():
        context = {
            'my_votes': Votes.objects.filter(voter=voter).select_related('position', 'candidate'),
            'voter': voter,
            'page_title': 'Ballot Confirmation',
        }
        return render(request, "voting/voter/result.html", context)

    documents_submitted = bool(
        voter.registration_card and voter.student_id_document)
    if (
        not voter.email_verified
        or voter.verification_status != Voter.VERIFICATION_APPROVED
    ):
        can_upload = (
            voter.verification_status == Voter.VERIFICATION_REJECTED
            or not documents_submitted
        )
        context = {
            'page_title': 'Student Document Verification',
            'voter': voter,
            'documents_submitted': documents_submitted,
            'can_upload_documents': can_upload,
            'documents_form': StudentDocumentsForm(instance=voter) if can_upload else None,
        }
        return render(request, "voting/voter/student_verification.html", context)

    # Hard gate when polls are closed or paused
    if not _polls_are_open():
        timer = load_poll_timer()
        return render(request, "voting/voter/polls_closed.html", {
            'page_title': 'Polls Closed' if timer['status'] == 'closed' else 'Polls Paused',
            'timer_status': timer['status'],
            'voter': voter,
        })

    # * Check if this voter has been verified
    if voter.otp is None or voter.verified == False:
        if not settings.SEND_OTP:
            msg = bypass_otp()
            messages.success(request, msg)
            return redirect(reverse('show_ballot'))
        else:
            return redirect(reverse('voterVerify'))
    else:
        return redirect(reverse('show_ballot'))


def upload_student_documents(request):
    voter = request.user.voter
    can_upload = (
        not voter.voted
        and voter.verification_status != Voter.VERIFICATION_APPROVED
        and (
            voter.verification_status == Voter.VERIFICATION_REJECTED
            or not voter.registration_card
            or not voter.student_id_document
        )
    )
    if not can_upload:
        messages.error(request, 'You can replace documents only after a rejection.')
        return redirect(reverse('voterDashboard'))
    if request.method != 'POST':
        return redirect(reverse('voterDashboard'))

    form = StudentDocumentsForm(
        request.POST, request.FILES, instance=voter)
    if form.is_valid():
        voter = form.save(commit=False)
        voter.verification_status = Voter.VERIFICATION_PENDING
        voter.verification_note = ''
        voter.verification_reviewed_at = None
        voter.verification_reviewed_by = None
        voter.save()
        messages.success(request, 'Documents uploaded. Your voter eligibility is pending admin review.')
        return redirect(reverse('voterDashboard'))

    context = {
        'page_title': 'Student Document Verification',
        'voter': voter,
        'documents_submitted': bool(voter.registration_card and voter.student_id_document),
        'can_upload_documents': True,
        'documents_form': form,
    }
    return render(request, "voting/voter/student_verification.html", context)


def verify(request):
    voter = request.user.voter
    if voter.voted or Votes.objects.filter(voter=voter).exists():
        messages.info(request, "You have already cast your one-time ballot.")
        return redirect(reverse('voterDashboard'))
    if not voter.email_verified or voter.verification_status != Voter.VERIFICATION_APPROVED:
        return redirect(reverse('voterDashboard'))
    if not _polls_are_open():
        messages.error(request, _closed_poll_message())
        return redirect(reverse('voterDashboard'))
    context = {
        'page_title': 'OTP Verification'
    }
    return render(request, "voting/voter/verify.html", context)


def resend_otp(request):
    """API For SMS
    I used https://www.multitexter.com/ API to send SMS
    You might not want to use this or this service might not be available in your Country
    For quick and easy access, Toggle the SEND_OTP from True to False in settings.py
    """
    user = request.user
    voter = user.voter
    if not voter.email_verified:
        return JsonResponse({
            "data": "Please verify your email address before OTP verification.",
            "error": True,
        }, status=403)
    if voter.verification_status != Voter.VERIFICATION_APPROVED:
        return JsonResponse({
            "data": "Your student documents must be approved before OTP verification.",
            "error": True,
        }, status=403)
    if not _polls_are_open():
        return JsonResponse({
            "data": _closed_poll_message(),
            "error": True,
        }, status=403)
    if voter.voted:
        return JsonResponse({
            "data": "You have already voted. Voting is strictly one-time.",
            "error": True,
        }, status=403)
    error = False
    if settings.SEND_OTP:
        if voter.otp_sent >= 3:
            error = True
            response = "You have requested OTP three times. You cannot do this again! Please enter previously sent OTP"
        else:
            phone = voter.phone
            # Now, check if an OTP has been generated previously for this voter
            otp = voter.otp
            if otp is None:
                # Generate new OTP
                otp = generate_otp()
                voter.otp = otp
                voter.save()
            try:
                msg = "Dear " + str(user) + ", kindly use " + \
                    str(otp) + " as your OTP"
                message_is_sent = send_sms(phone, msg)
                if message_is_sent:  # * OTP was sent successfully
                    # Update how many OTP has been sent to this voter
                    # Limited to Three so voters don't exhaust OTP balance
                    voter.otp_sent = voter.otp_sent + 1
                    voter.save()

                    response = "OTP has been sent to your phone number. Please provide it in the box provided below"
                else:
                    error = True
                    response = "OTP not sent. Please try again"
            except Exception as e:
                response = "OTP could not be sent." + str(e)

                # * Send OTP
    else:
        #! Update all Voters record and set OTP to 0000
        #! Bypass OTP verification by updating verified to 1
        #! Redirect voters to ballot page
        response = bypass_otp()
    return JsonResponse({"data": response, "error": error})


def bypass_otp():
    Voter.objects.all().filter(otp=None, verified=False).update(otp="0000", verified=True)
    response = "Kindly cast your vote"
    return response


def send_sms(phone_number, msg):
    """Read More
    https://www.multitexter.com/developers
    """
    import requests
    import os
    import json
    response = ""
    email = os.environ.get('SMS_EMAIL')
    password = os.environ.get('SMS_PASSWORD')
    if email is None or password is None:
        raise Exception("Email/Password cannot be Null")
    url = "https://app.multitexter.com/v2/app/sms"
    data = {"email": email, "password": password, "message": msg,
            "sender_name": "OTP", "recipients": phone_number, "forcednd": 1}
    headers = {'Content-type': 'application/json', 'Accept': 'text/plain'}
    r = requests.post(url, data=json.dumps(data), headers=headers)
    response = r.json()
    status = response.get('status', 0)
    if str(status) == '1':
        return True
    else:
        return False


def verify_otp(request):
    voter = request.user.voter
    if not voter.email_verified:
        messages.error(request, 'Please verify your email address before voting.')
        return redirect(reverse('voterDashboard'))
    if voter.verification_status != Voter.VERIFICATION_APPROVED:
        messages.error(request, 'Your student documents must be approved before voting.')
        return redirect(reverse('voterDashboard'))
    if not _polls_are_open():
        messages.error(request, _closed_poll_message())
        return redirect(reverse('voterDashboard'))
    if voter.voted or Votes.objects.filter(voter=voter).exists():
        messages.error(request, "You have already cast your one-time ballot.")
        return redirect(reverse('voterDashboard'))
    error = True
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    else:
        otp = request.POST.get('otp')
        if otp is None:
            messages.error(request, "Please provide valid OTP")
        else:
            # Get User OTP
            voter = request.user.voter
            db_otp = voter.otp
            if db_otp != otp:
                messages.error(request, "Provided OTP is not valid")
            else:
                messages.success(
                    request, "You are now verified. Please cast your vote")
                voter.verified = True
                voter.save()
                error = False
    if error:
        return redirect(reverse('voterVerify'))
    return redirect(reverse('show_ballot'))


def show_ballot(request):
    voter = request.user.voter
    if voter.voted or Votes.objects.filter(voter=voter).exists():
        messages.error(request, "You have voted already. Voting is strictly one-time.")
        return redirect(reverse('voterDashboard'))
    if not voter.email_verified:
        messages.error(request, 'Please verify your real email address before accessing the ballot.')
        return redirect(reverse('voterDashboard'))
    if voter.verification_status != Voter.VERIFICATION_APPROVED:
        messages.error(request, 'Your student documents must be approved before voting.')
        return redirect(reverse('voterDashboard'))
    if not _polls_are_open():
        messages.error(request, _closed_poll_message())
        return redirect(reverse('voterDashboard'))
    ballot = generate_ballot(display_controls=False)
    context = {
        'ballot': ballot,
        'page_title': 'Cast Ballot',
    }
    return render(request, "voting/voter/ballot.html", context)


def preview_vote(request):
    voter = request.user.voter
    if not voter.email_verified:
        return JsonResponse({
            'error': True,
            'message': ['Please verify your email address before voting.'],
            'list': '',
        }, status=403)
    if voter.verification_status != Voter.VERIFICATION_APPROVED:
        return JsonResponse({
            'error': True,
            'message': ['Your student documents must be approved before voting.'],
            'list': '',
        }, status=403)
    if not _polls_are_open():
        return JsonResponse({
            'error': True,
            'message': [_closed_poll_message()],
            'list': '',
        }, status=403)
    if voter.voted or Votes.objects.filter(voter=voter).exists():
        return JsonResponse({
            'error': True,
            'message': ['You have already cast your one-time ballot.'],
            'list': '',
        }, status=403)
    error = False
    response_messages = []
    output = ""
    if request.method != 'POST':
        error = True
        response_messages.append("Please browse the system properly")
    else:
        form = dict(request.POST)
        form.pop('csrfmiddlewaretoken', None)
        positions = Position.objects.order_by('priority').all()
        for position in positions:
            max_vote = position.max_vote
            pos = slugify(position.name)
            pos_label = escape(_format_position_label(position.name))
            if position.max_vote > 1:
                this_key = pos + "[]"
                form_position = form.get(this_key)
                if form_position is None:
                    continue
                if len(form_position) > max_vote:
                    error = True
                    response_messages.append(
                        f"You can only choose {max_vote} candidates for {position.name}"
                    )
                else:
                    items_html = ""
                    for form_candidate_id in form_position:
                        try:
                            candidate = Candidate.objects.get(
                                id=form_candidate_id, position=position)
                            items_html += (
                                f'<li class="flex items-center gap-2 text-sm font-semibold text-slate-900">'
                                f'<span class="inline-block h-2 w-2 rounded-full bg-[#EAB308]"></span>'
                                f'{escape(candidate.fullname)}</li>'
                            )
                        except Exception:
                            error = True
                            response_messages.append("Please, browse the system properly")
                    output += (
                        f'<div class="flex flex-col gap-1.5 border-b border-slate-100 py-3 last:border-b-0 sm:flex-row sm:items-center sm:justify-between">'
                        f'<span class="text-xs font-semibold uppercase tracking-wider text-slate-500">{pos_label}</span>'
                        f'<ul class="space-y-1 list-none p-0 m-0">{items_html}</ul>'
                        f'</div>'
                    )
            else:
                this_key = pos
                form_position = form.get(this_key)
                if form_position is None:
                    continue
                try:
                    form_position = form_position[0]
                    candidate = Candidate.objects.get(
                        position=position, id=form_position)
                    output += (
                        f'<div class="flex flex-col gap-1.5 border-b border-slate-100 py-3 last:border-b-0 sm:flex-row sm:items-center sm:justify-between">'
                        f'<span class="text-xs font-semibold uppercase tracking-wider text-slate-500">{pos_label}</span>'
                        f'<span class="inline-flex items-center gap-2 text-sm font-semibold text-slate-900">'
                        f'<span class="inline-block h-2 w-2 rounded-full bg-[#EAB308]"></span>'
                        f'{escape(candidate.fullname)}</span>'
                        f'</div>'
                    )
                except Exception:
                    error = True
                    response_messages.append("Please, browse the system properly")
    context = {
        'error': error,
        'message': response_messages,
        'list': output,
    }
    return JsonResponse(context, safe=False)


def submit_ballot(request):
    if not request.user.voter.email_verified:
        messages.error(request, 'Please verify your email address before voting.')
        return redirect(reverse('voterDashboard'))
    if request.user.voter.verification_status != Voter.VERIFICATION_APPROVED:
        messages.error(request, 'Your student documents must be approved before voting.')
        return redirect(reverse('voterDashboard'))
    if not _polls_are_open():
        messages.error(request, _closed_poll_message())
        return redirect(reverse('voterDashboard'))
    if request.method != 'POST':
        messages.error(request, "Please, browse the system properly")
        return redirect(reverse('show_ballot'))

    form = dict(request.POST)
    form.pop('csrfmiddlewaretoken', None)
    form.pop('submit_vote', None)

    if len(form.keys()) < 1:
        messages.error(request, "Please select at least one candidate")
        return redirect(reverse('show_ballot'))

    positions = Position.objects.order_by('priority').all()
    selected_pairs = []

    for position in positions:
        max_vote = position.max_vote
        pos = slugify(position.name)
        if position.max_vote > 1:
            form_position = form.get(pos + "[]")
            if form_position is None:
                continue
            unique_ids = list(dict.fromkeys(form_position))
            if len(unique_ids) > max_vote:
                messages.error(
                    request,
                    f"You can only choose {max_vote} candidates for {position.name}",
                )
                return redirect(reverse('show_ballot'))
            for form_candidate_id in unique_ids:
                try:
                    candidate = Candidate.objects.get(
                        id=form_candidate_id, position=position)
                except Candidate.DoesNotExist:
                    messages.error(request, "Invalid candidate selection.")
                    return redirect(reverse('show_ballot'))
                selected_pairs.append((position, candidate))
        else:
            form_position = form.get(pos)
            if form_position is None:
                continue
            try:
                candidate = Candidate.objects.get(
                    position=position, id=form_position[0])
            except Candidate.DoesNotExist:
                messages.error(request, "Invalid candidate selection.")
                return redirect(reverse('show_ballot'))
            selected_pairs.append((position, candidate))

    if not selected_pairs:
        messages.error(request, "Please select at least one valid candidate.")
        return redirect(reverse('show_ballot'))

    try:
        with transaction.atomic():
            voter = Voter.objects.select_for_update().get(pk=request.user.voter.pk)
            if not _polls_are_open():
                messages.error(request, _closed_poll_message())
                return redirect(reverse('voterDashboard'))
            if voter.voted or Votes.objects.filter(voter=voter).exists():
                messages.error(
                    request,
                    "You have already voted. Each voter is strictly limited to one ballot.",
                )
                return redirect(reverse('voterDashboard'))

            created_ids = []
            for position, candidate in selected_pairs:
                vote = Votes.objects.create(
                    voter=voter,
                    position=position,
                    candidate=candidate,
                )
                created_ids.append(vote.id)

            cast_at = timezone.now()
            receipt_code = generate_vote_receipt_code(voter.id, created_ids, cast_at)
            voter.voted = True
            voter.voted_at = cast_at
            voter.vote_receipt_code = receipt_code
            voter.save(update_fields=['voted', 'voted_at', 'vote_receipt_code'])
    except IntegrityError:
        messages.error(
            request,
            "Your vote has already been recorded. Duplicate submissions are blocked.",
        )
        return redirect(reverse('voterDashboard'))

    email_sent = send_vote_confirmation_email(voter, len(selected_pairs))
    if email_sent:
        messages.success(
            request,
            f"Vote recorded (Receipt: {voter.vote_receipt_code}). A confirmation email has been sent to {voter.admin.email}.",
        )
    else:
        messages.success(
            request,
            f"Vote recorded (Receipt: {voter.vote_receipt_code}).",
        )
    return redirect(reverse('voterDashboard'))
