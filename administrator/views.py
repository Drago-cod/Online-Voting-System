from django.shortcuts import render, reverse, redirect, get_object_or_404
from django.db.models import Count
from voting.models import Voter, Position, Candidate, Votes
from voting.timer_utils import update_poll_timer_state
from account.models import CustomUser
from account.forms import CustomUserForm
from voting.forms import *
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.http import JsonResponse, HttpResponse, FileResponse, Http404
from django.conf import settings
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
import json  # Not used
from django_renderpdf.views import PDFView


def find_n_winners(data, n):
    """Read More
    https://www.geeksforgeeks.org/python-program-to-find-n-largest-elements-from-a-list/
    """
    final_list = []
    candidate_data = data[:]
    # print("Candidate = ", str(candidate_data))
    for i in range(0, n):
        max1 = 0
        if len(candidate_data) == 0:
            continue
        this_winner = max(candidate_data, key=lambda x: x['votes'])
        # TODO: Check if None
        this = this_winner['name'] + \
            " with " + str(this_winner['votes']) + " votes"
        final_list.append(this)
        candidate_data.remove(this_winner)
    return ", &nbsp;".join(final_list)


class PrintView(PDFView):
    template_name = 'admin/print.html'
    prompt_download = True

    @property
    def download_name(self):
        return "result.pdf"

    def get_context_data(self, *args, **kwargs):
        title = "E-voting"
        try:
            file = open(settings.ELECTION_TITLE_PATH, 'r')
            title = file.read()
        except:
            pass
        context = super().get_context_data(*args, **kwargs)
        position_data = {}
        for position in Position.objects.all():
            candidate_data = []
            winner = ""
            for candidate in Candidate.objects.filter(position=position):
                this_candidate_data = {}
                votes = Votes.objects.filter(candidate=candidate).count()
                this_candidate_data['name'] = candidate.fullname
                this_candidate_data['votes'] = votes
                candidate_data.append(this_candidate_data)
            print("Candidate Data For  ", str(
                position.name), " = ", str(candidate_data))
            # ! Check Winner
            if len(candidate_data) < 1:
                winner = "Position does not have candidates"
            else:
                # Check if max_vote is more than 1
                if position.max_vote > 1:
                    winner = find_n_winners(candidate_data, position.max_vote)
                else:

                    winner = max(candidate_data, key=lambda x: x['votes'])
                    if winner['votes'] == 0:
                        winner = "No one voted for this yet position, yet."
                    else:
                        """
                        https://stackoverflow.com/questions/18940540/how-can-i-count-the-occurrences-of-an-item-in-a-list-of-dictionaries
                        """
                        count = sum(1 for d in candidate_data if d.get(
                            'votes') == winner['votes'])
                        if count > 1:
                            winner = f"There are {count} candidates with {winner['votes']} votes"
                        else:
                            winner = "Winner : " + winner['name']
            print("Candidate Data For  ", str(
                position.name), " = ", str(candidate_data))
            position_data[_format_position_title(position.name)] = {
                'candidate_data': candidate_data,
                'winner': winner,
                'max_vote': position.max_vote,
                'total_votes': sum(item['votes'] for item in candidate_data),
            }
        context['title'] = (title or 'E-voting').strip()
        context['positions'] = position_data
        context['generated_at'] = timezone.now()
        context['total_voters'] = Voter.objects.count()
        context['voted_voters'] = Voter.objects.filter(voted=True).count()
        context['total_votes_cast'] = Votes.objects.count()
        return context


def _format_position_title(name):
    cleaned = (name or '').replace('-', ' ').replace('_', ' ')
    return ' '.join(word.capitalize() for word in cleaned.split())


def _format_percentage(value):
    rounded = round(value, 1)
    if float(rounded).is_integer():
        return int(rounded)
    return rounded


def _initials(name):
    parts = [part for part in (name or '').strip().split() if part]
    if not parts:
        return 'NA'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def dashboard(request):
    positions = Position.objects.all().order_by('priority')
    candidates = Candidate.objects.select_related('position').all()
    voters = Voter.objects.select_related('admin').all()
    voted_voters = voters.filter(voted=True)

    position_count = positions.count()
    candidate_count = candidates.count()
    voters_count = voters.count()
    voted_voters_count = voted_voters.count()
    remaining_voters_count = max(voters_count - voted_voters_count, 0)
    turnout_percentage = (
        _format_percentage((voted_voters_count / voters_count) * 100)
        if voters_count > 0 else 0
    )
    pending_verifications_count = voters.exclude(
        verification_status=Voter.VERIFICATION_APPROVED
    ).count()

    vote_counts_by_candidate = dict(
        Votes.objects.values_list('candidate_id').annotate(total=Count('id'))
    )
    vote_counts_by_voter = dict(
        Votes.objects.values_list('voter_id').annotate(total=Count('id'))
    )

    candidates_by_position = {}
    for candidate in candidates:
        candidates_by_position.setdefault(candidate.position_id, []).append(candidate)

    chart_data = {}
    tally_cards = []

    for position in positions:
        pos_candidates = candidates_by_position.get(position.id, [])
        list_of_candidates = []
        votes_count = []
        candidate_rows = []

        for candidate in pos_candidates:
            votes = vote_counts_by_candidate.get(candidate.id, 0)
            list_of_candidates.append(candidate.fullname)
            votes_count.append(votes)
            candidate_rows.append({
                'id': candidate.id,
                'fullname': candidate.fullname,
                'initials': _initials(candidate.fullname),
                'photo_url': candidate.photo.url if candidate.photo else '',
                'votes': votes,
            })

        total_votes = sum(votes_count)
        max_votes = max(votes_count) if votes_count else 0
        for row in candidate_rows:
            raw_pct = (row['votes'] / total_votes) * 100 if total_votes > 0 else 0
            row['percentage'] = _format_percentage(raw_pct)
            row['bar_width'] = round(raw_pct, 2)
            row['is_leader'] = row['votes'] > 0 and row['votes'] == max_votes

        candidate_rows.sort(key=lambda item: (-item['votes'], item['fullname'].lower()))

        chart_data[position] = {
            'candidates': list_of_candidates,
            'votes': votes_count,
            'pos_id': position.id
        }
        tally_cards.append({
            'id': position.id,
            'name': position.name,
            'display_name': _format_position_title(position.name),
            'max_vote': position.max_vote,
            'total_votes': total_votes,
            'candidates': candidate_rows,
        })

    audit_entries = []
    for admin_user in CustomUser.objects.filter(
        user_type='1', last_login__isnull=False
    ).order_by('-last_login')[:2]:
        full_name = f"{admin_user.last_name} {admin_user.first_name}".strip() or admin_user.email
        audit_entries.append((
            admin_user.last_login,
            {
                'event': 'Admin Session Authenticated',
                'detail': 'Dashboard access granted',
                'actor': full_name,
                'identifier': admin_user.email,
                'timestamp': admin_user.last_login,
                'status': 'Verified',
                'tone': 'emerald',
                'icon': 'shield-check',
            },
        ))

    for voter in voters:
        voter_name = f"{voter.admin.first_name} {voter.admin.last_name}".strip() or voter.admin.email
        voter_code = f"VOT-{voter.id:03d}"
        if voter.voted:
            ballot_count = vote_counts_by_voter.get(voter.id, 0)
            vote_ts = voter.admin.last_login or voter.admin.updated_at or voter.admin.created_at
            audit_entries.append((
                vote_ts,
                {
                    'event': 'Ballot Cast',
                    'detail': f"{ballot_count} {'position' if ballot_count == 1 else 'positions'} recorded",
                    'actor': voter_name,
                    'identifier': voter_code,
                    'timestamp': vote_ts,
                    'status': 'Recorded',
                    'tone': 'gold',
                    'icon': 'vote',
                },
            ))
        if voter.verification_reviewed_at:
            approved = voter.verification_status == Voter.VERIFICATION_APPROVED
            audit_entries.append((
                voter.verification_reviewed_at,
                {
                    'event': 'Student ID Approved' if approved else 'Student ID Rejected',
                    'detail': 'Eligibility review completed',
                    'actor': voter_name,
                    'identifier': voter_code,
                    'timestamp': voter.verification_reviewed_at,
                    'status': 'Approved' if approved else 'Rejected',
                    'tone': 'emerald' if approved else 'red',
                    'icon': 'badge-check' if approved else 'shield-alert',
                },
            ))
        elif voter.verification_status == Voter.VERIFICATION_PENDING:
            pending_ts = voter.admin.updated_at or voter.admin.created_at
            audit_entries.append((
                pending_ts,
                {
                    'event': 'Verification Queued',
                    'detail': 'Awaiting admin document review',
                    'actor': voter_name,
                    'identifier': voter_code,
                    'timestamp': pending_ts,
                    'status': 'Pending',
                    'tone': 'amber',
                    'icon': 'clock',
                },
            ))

    audit_entries.sort(key=lambda item: item[0], reverse=True)
    audit_logs = [entry for _, entry in audit_entries[:5]]

    admin_name = (
        f"{request.user.last_name} {request.user.first_name}".strip()
        if request.user.is_authenticated else "System Administrator"
    ) or "System Administrator"

    top_candidates = []
    for card in tally_cards:
        for cand in card['candidates']:
            top_candidates.append({
                'fullname': cand['fullname'],
                'initials': cand['initials'],
                'photo_url': cand['photo_url'],
                'position_name': card['display_name'],
                'votes': cand['votes'],
                'percentage': cand['percentage'],
                'is_leader': cand['is_leader'],
            })
    top_candidates.sort(key=lambda item: (-item['votes'], -item['percentage'], item['fullname'].lower()))

    context = {
        'position_count': position_count,
        'candidate_count': candidate_count,
        'voters_count': voters_count,
        'voted_voters_count': voted_voters_count,
        'remaining_voters_count': remaining_voters_count,
        'turnout_percentage': turnout_percentage,
        'pending_verifications_count': pending_verifications_count,
        'total_ballots_cast': Votes.objects.count(),
        'positions': positions,
        'chart_data': chart_data,
        'tally_cards': tally_cards,
        'top_candidates': top_candidates[:5],
        'audit_logs': audit_logs,
        'admin_name': admin_name,
        'admin_initials': _initials(admin_name),
        'page_title': "Dashboard",
    }
    return render(request, "admin/home.html", context)


def voters(request):
    voters = Voter.objects.select_related('admin').all()
    userForm = CustomUserForm(request.POST or None)
    voterForm = VoterForm(request.POST or None, request.FILES or None)
    context = {
        'form1': userForm,
        'form2': voterForm,
        'voters': voters,
        'page_title': 'Voters List'
    }
    if request.method == 'POST':
        if userForm.is_valid() and voterForm.is_valid():
            user = userForm.save(commit=False)
            voter = voterForm.save(commit=False)
            voter.admin = user
            user.save()
            voter.save()
            messages.success(request, "New voter created")
        else:
            messages.error(request, "Form validation failed")
    return render(request, "admin/voters.html", context)


def _is_election_admin(user):
    return user.is_authenticated and user.user_type == '1'


@user_passes_test(_is_election_admin)
def student_verifications(request):
    voters = Voter.objects.exclude(
        verification_status=Voter.VERIFICATION_APPROVED
    ).select_related('admin').order_by('verification_status', 'admin__last_name')
    return render(request, 'admin/student_verifications.html', {
        'voters': voters,
        'page_title': 'Student Document Verification',
    })


@user_passes_test(_is_election_admin)
@require_GET
def student_verification_document(request, voter_id, document_type):
    document_fields = {
        'registration-card': 'registration_card',
        'student-id': 'student_id_document',
    }
    field_name = document_fields.get(document_type)
    if field_name is None:
        raise Http404

    voter = get_object_or_404(Voter, pk=voter_id)
    document = getattr(voter, field_name)
    if not document or not document.storage.exists(document.name):
        raise Http404

    return FileResponse(
        document.open('rb'),
        as_attachment=True,
        filename=document.name.rsplit('/', 1)[-1],
        content_type='application/octet-stream',
    )


@user_passes_test(_is_election_admin)
@require_POST
def review_student_verification(request, voter_id):
    voter = get_object_or_404(Voter, pk=voter_id)
    action = request.POST.get('action')
    if action not in ('approve', 'reject'):
        messages.error(request, 'Choose whether to approve or reject the documents.')
        return redirect('studentVerifications')

    if action == 'approve':
        documents = (voter.registration_card, voter.student_id_document)
        if not all(document and document.storage.exists(document.name) for document in documents):
            messages.error(request, 'Both student documents must be uploaded before approval.')
            return redirect('studentVerifications')
        voter.verification_status = Voter.VERIFICATION_APPROVED
        voter.verification_note = ''
        messages.success(request, 'Student documents approved. The voter can now continue to OTP verification.')
    else:
        voter.verification_status = Voter.VERIFICATION_REJECTED
        voter.verification_note = request.POST.get('verification_note', '').strip()
        messages.success(request, 'Documents rejected. The voter must upload both documents again.')

    voter.verification_reviewed_at = timezone.now()
    voter.verification_reviewed_by = request.user
    voter.save(update_fields=[
        'verification_status',
        'verification_note',
        'verification_reviewed_at',
        'verification_reviewed_by',
    ])
    return redirect('studentVerifications')


def view_voter_by_id(request):
    voter_id = request.GET.get('id', None)
    voter = Voter.objects.filter(id=voter_id)
    context = {}
    if not voter.exists():
        context['code'] = 404
    else:
        context['code'] = 200
        voter = voter[0]
        context['first_name'] = voter.admin.first_name
        context['last_name'] = voter.admin.last_name
        context['phone'] = voter.phone
        context['id'] = voter.id
        context['email'] = voter.admin.email
        context['student_id_number'] = voter.student_id_number or ''
    return JsonResponse(context)


def view_position_by_id(request):
    pos_id = request.GET.get('id', None)
    pos = Position.objects.filter(id=pos_id)
    context = {}
    if not pos.exists():
        context['code'] = 404
    else:
        context['code'] = 200
        pos = pos[0]
        context['name'] = pos.name
        context['max_vote'] = pos.max_vote
        context['id'] = pos.id
    return JsonResponse(context)


def updateVoter(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
        return redirect(reverse('adminViewVoters'))

    try:
        instance = Voter.objects.get(id=request.POST.get('id'))
    except Voter.DoesNotExist:
        messages.error(request, "Voter not found")
        return redirect(reverse('adminViewVoters'))

    user_form = CustomUserForm(request.POST, instance=instance.admin)
    voter_form = VoterForm(
        request.POST, request.FILES or None, instance=instance)
    if user_form.is_valid() and voter_form.is_valid():
        user_form.save()
        voter = voter_form.save(commit=False)
        if 'registration_card' in request.FILES or 'student_id_document' in request.FILES:
            voter.verification_status = Voter.VERIFICATION_PENDING
            voter.verification_note = ''
            voter.verification_reviewed_at = None
            voter.verification_reviewed_by = None
        voter.save()
        messages.success(request, "Voter's bio updated")
    else:
        messages.error(request, "Voter details failed validation")

    return redirect(reverse('adminViewVoters'))


def deleteVoter(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    try:
        admin = Voter.objects.get(id=request.POST.get('id')).admin
        admin.delete()
        messages.success(request, "Voter Has Been Deleted")
    except:
        messages.error(request, "Access To This Resource Denied")

    return redirect(reverse('adminViewVoters'))


def viewPositions(request):
    positions = Position.objects.order_by('-priority').all()
    form = PositionForm(request.POST or None)
    context = {
        'positions': positions,
        'form1': form,
        'page_title': "Positions"
    }
    if request.method == 'POST':
        if form.is_valid():
            form = form.save(commit=False)
            form.priority = positions.count() + 1  # Just in case it is empty.
            form.save()
            messages.success(request, "New Position Created")
        else:
            messages.error(request, "Form errors")
    return render(request, "admin/positions.html", context)


def updatePosition(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    try:
        instance = Position.objects.get(id=request.POST.get('id'))
        pos = PositionForm(request.POST or None, instance=instance)
        pos.save()
        messages.success(request, "Position has been updated")
    except:
        messages.error(request, "Access To This Resource Denied")

    return redirect(reverse('viewPositions'))


def deletePosition(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    try:
        pos = Position.objects.get(id=request.POST.get('id'))
        pos.delete()
        messages.success(request, "Position Has Been Deleted")
    except:
        messages.error(request, "Access To This Resource Denied")

    return redirect(reverse('viewPositions'))


def viewCandidates(request):
    candidates = Candidate.objects.select_related('position').all()
    form = CandidateForm(request.POST or None, request.FILES or None)
    context = {
        'candidates': candidates,
        'form1': form,
        'page_title': 'Candidates'
    }
    if request.method == 'POST':
        if form.is_valid():
            form = form.save()
            messages.success(request, "New Candidate Created")
        else:
            messages.error(request, "Form errors")
    return render(request, "admin/candidates.html", context)


def updateCandidate(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    try:
        candidate_id = request.POST.get('id')
        candidate = Candidate.objects.get(id=candidate_id)
        form = CandidateForm(request.POST or None,
                             request.FILES or None, instance=candidate)
        if form.is_valid():
            form.save()
            messages.success(request, "Candidate Data Updated")
        else:
            messages.error(request, "Form has errors")
    except:
        messages.error(request, "Access To This Resource Denied")

    return redirect(reverse('viewCandidates'))


def deleteCandidate(request):
    if request.method != 'POST':
        messages.error(request, "Access Denied")
    try:
        pos = Candidate.objects.get(id=request.POST.get('id'))
        pos.delete()
        messages.success(request, "Candidate Has Been Deleted")
    except:
        messages.error(request, "Access To This Resource Denied")

    return redirect(reverse('viewCandidates'))


def view_candidate_by_id(request):
    candidate_id = request.GET.get('id', None)
    candidate = Candidate.objects.filter(id=candidate_id)
    context = {}
    if not candidate.exists():
        context['code'] = 404
    else:
        candidate = candidate[0]
        context['code'] = 200
        context['fullname'] = candidate.fullname
        previous = CandidateForm(instance=candidate)
        context['form'] = str(previous.as_p())
    return JsonResponse(context)


def ballot_position(request):
    context = {
        'page_title': "Ballot Position"
    }
    return render(request, "admin/ballot_position.html", context)


def update_ballot_position(request, position_id, up_or_down):
    try:
        context = {
            'error': False
        }
        position = Position.objects.get(id=position_id)
        if up_or_down == 'up':
            priority = position.priority - 1
            if priority == 0:
                context['error'] = True
                output = "This position is already at the top"
            else:
                Position.objects.filter(priority=priority).update(
                    priority=(priority+1))
                position.priority = priority
                position.save()
                output = "Moved Up"
        else:
            priority = position.priority + 1
            if priority > Position.objects.all().count():
                output = "This position is already at the bottom"
                context['error'] = True
            else:
                Position.objects.filter(priority=priority).update(
                    priority=(priority-1))
                position.priority = priority
                position.save()
                output = "Moved Down"
        context['message'] = output
    except Exception as e:
        context['message'] = e

    return JsonResponse(context)


def ballot_title(request):
    from urllib.parse import urlparse
    url = urlparse(request.META['HTTP_REFERER']).path
    from django.urls import resolve
    try:
        redirect_url = resolve(url)
        title = request.POST.get('title', 'No Name')
        file = open(settings.ELECTION_TITLE_PATH, 'w')
        file.write(title)
        file.close()
        messages.success(
            request, "Election title has been changed to " + str(title))
        return redirect(url)
    except Exception as e:
        messages.error(request, e)
        return redirect("/")


@user_passes_test(_is_election_admin)
@require_POST
def update_poll_timer(request):
    action = request.POST.get('action', 'set').strip().lower()
    if action not in ('set', 'extend', 'pause', 'resume', 'close'):
        action = 'set'

    try:
        hours = int(request.POST.get('hours', 0) or 0)
    except (TypeError, ValueError):
        hours = 0
    try:
        minutes = int(request.POST.get('minutes', 0) or 0)
    except (TypeError, ValueError):
        minutes = 0
    try:
        extend_minutes = int(request.POST.get('extend_minutes', 60) or 60)
    except (TypeError, ValueError):
        extend_minutes = 60

    timer = update_poll_timer_state(
        action=action,
        hours=hours,
        minutes=minutes,
        extend_minutes=extend_minutes,
    )

    label_map = {
        'set': f"Poll countdown set to {timer['initial_display']}.",
        'extend': f"Poll closing time extended by {extend_minutes} minutes.",
        'pause': "Election poll timer paused.",
        'resume': "Election poll timer resumed.",
        'close': "Polls marked as closed.",
    }
    msg = label_map.get(action, "Poll timer updated.")

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'message': msg, 'timer': timer})

    messages.success(request, msg)
    next_url = request.META.get('HTTP_REFERER')
    return redirect(next_url or reverse('adminDashboard'))


def viewVotes(request):
    votes = Votes.objects.select_related('voter__admin', 'candidate', 'position').all()
    context = {
        'votes': votes,
        'distinct_voters_count': votes.values('voter_id').distinct().count(),
        'distinct_positions_count': votes.values('position_id').distinct().count(),
        'page_title': 'Votes'
    }
    return render(request, "admin/votes.html", context)


def resetVote(request):
    Votes.objects.all().delete()
    Voter.objects.all().update(
        voted=False,
        voted_at=None,
        vote_receipt_code='',
        verified=False,
        otp=None,
    )
    messages.success(request, "All votes has been reset")
    return redirect(reverse('viewVotes'))
