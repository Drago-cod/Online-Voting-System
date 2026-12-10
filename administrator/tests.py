import os
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from voting.models import Candidate, Position, Voter, Votes


class AdminDashboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            email='admin-dashboard@example.com',
            password='Safe-admin-password-2026',
        )
        self.client.force_login(self.admin)

    def test_dashboard_renders_empty_state_cleanly(self):
        response = self.client.get(reverse('adminDashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['position_count'], 0)
        self.assertEqual(response.context['candidate_count'], 0)
        self.assertEqual(response.context['voters_count'], 0)
        self.assertEqual(response.context['voted_voters_count'], 0)
        self.assertEqual(response.context['turnout_percentage'], 0)
        self.assertContains(response, 'No election positions configured')
        self.assertContains(response, 'Voter Turnout Overview')
        self.assertContains(response, 'Recent Activity')

    def test_dashboard_computes_tallies_turnout_and_audit_log(self):
        User = get_user_model()
        president = Position.objects.create(
            name='Guild-president', max_vote=1, priority=1)
        secretary = Position.objects.create(
            name='General Secretary', max_vote=1, priority=2)

        daniel = Candidate.objects.create(
            fullname='Daniel Joshic', bio='Leader', position=president)
        babrah = Candidate.objects.create(
            fullname='Nantege Babrah', bio='Challenger', position=president)
        mary = Candidate.objects.create(
            fullname='Kahindo Mary', bio='Secretary', position=secretary)

        user1 = User.objects.create_user(
            email='voter1@example.com',
            password='Safe-voter-password-1',
            first_name='Daniel',
            last_name='Ntege',
        )
        user2 = User.objects.create_user(
            email='voter2@example.com',
            password='Safe-voter-password-2',
            first_name='Drago',
            last_name='Samuel',
        )
        voter1 = Voter.objects.create(
            admin=user1, phone='07000000001', verified=True, voted=True)
        voter2 = Voter.objects.create(
            admin=user2, phone='07000000002', verified=True, voted=True)

        Votes.objects.create(voter=voter1, position=president, candidate=daniel)
        Votes.objects.create(voter=voter2, position=president, candidate=daniel)
        Votes.objects.create(voter=voter1, position=secretary, candidate=mary)
        Votes.objects.create(voter=voter2, position=secretary, candidate=mary)

        response = self.client.get(reverse('adminDashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['position_count'], 2)
        self.assertEqual(response.context['candidate_count'], 3)
        self.assertEqual(response.context['voters_count'], 2)
        self.assertEqual(response.context['voted_voters_count'], 2)
        self.assertEqual(response.context['remaining_voters_count'], 0)
        self.assertEqual(response.context['turnout_percentage'], 100)

        tally_cards = response.context['tally_cards']
        self.assertEqual(len(tally_cards), 2)
        self.assertEqual(tally_cards[0]['display_name'], 'Guild President')
        self.assertEqual(tally_cards[0]['total_votes'], 2)
        self.assertEqual(tally_cards[0]['candidates'][0]['fullname'], 'Daniel Joshic')
        self.assertTrue(tally_cards[0]['candidates'][0]['is_leader'])
        self.assertEqual(tally_cards[0]['candidates'][0]['percentage'], 100)
        self.assertEqual(tally_cards[0]['candidates'][1]['fullname'], 'Nantege Babrah')
        self.assertFalse(tally_cards[0]['candidates'][1]['is_leader'])
        self.assertEqual(tally_cards[0]['candidates'][1]['percentage'], 0)

        self.assertEqual(tally_cards[1]['display_name'], 'General Secretary')
        self.assertEqual(tally_cards[1]['candidates'][0]['fullname'], 'Kahindo Mary')
        self.assertTrue(tally_cards[1]['candidates'][0]['is_leader'])

        self.assertGreaterEqual(len(response.context['audit_logs']), 2)
        self.assertContains(response, 'Guild President')
        self.assertContains(response, 'General Secretary')
        self.assertContains(response, '100% turnout')
        self.assertContains(response, 'Export PDF / Print')
        self.assertContains(response, reverse('printResult'))
        self.assertContains(response, reverse('ballot_title'))

    def test_all_admin_pages_use_modern_design_system(self):
        position = Position.objects.create(
            name='Guild-president', max_vote=1, priority=1)
        Candidate.objects.create(
            fullname='Daniel Joshic', bio='Service first', position=position)

        admin_routes = [
            ('adminDashboard', 'Votes Tally'),
            ('viewVotes', 'Recorded Votes'),
            ('adminViewVoters', 'Registered Voters'),
            ('studentVerifications', 'Student Document Verification'),
            ('viewPositions', 'Election Positions'),
            ('viewCandidates', 'Election Candidates'),
            ('ballot_position', 'Ballot Position Order'),
        ]

        for route_name, expected_heading in admin_routes:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_heading)
                self.assertContains(response, 'cdn.tailwindcss.com')
                self.assertContains(response, 'lucide.min.js')
                self.assertNotContains(response, 'AdminLTE')
                self.assertNotContains(response, 'bower_components')

        ballot_json = self.client.get(reverse('fetch_ballot'))
        self.assertEqual(ballot_json.status_code, 200)
        ballot_html = ballot_json.json()
        self.assertIn('Guild President', ballot_html)
        self.assertIn('Daniel Joshic', ballot_html)
        self.assertNotIn('box-solid', ballot_html)

    def test_auth_and_voter_pages_use_modern_design_system(self):
        self.client.logout()
        for route_name, expected_text in [
            ('account_login', 'Sign in to your account'),
            ('account_register', 'Create your student voter profile'),
        ]:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_text)
                self.assertContains(response, 'cdn.tailwindcss.com')
                self.assertNotContains(response, 'AdminLTE')

        User = get_user_model()
        position = Position.objects.create(
            name='Guild-president', max_vote=1, priority=1)
        candidate = Candidate.objects.create(
            fullname='Daniel Joshic', bio='Vision', position=position)

        voter_user = User.objects.create_user(
            email='modern-voter@example.com',
            password='Safe-voter-password-2026',
            first_name='Ada',
            last_name='Lovelace',
        )
        voter = Voter.objects.create(
            admin=voter_user,
            phone='07000000099',
            verification_status=Voter.VERIFICATION_APPROVED,
            verified=True,
            otp='0000',
        )
        self.client.force_login(voter_user)

        for route_name, expected_text in [
            ('voterVerify', 'Verify Your Identity'),
            ('show_ballot', 'Official Digital Ballot'),
        ]:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_text)
                self.assertContains(response, 'cdn.tailwindcss.com')
                self.assertNotContains(response, 'AdminLTE')

        preview = self.client.post(
            reverse('preview_vote'),
            {'guild-president': str(candidate.id)},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertFalse(preview.json()['error'])
        self.assertIn('Daniel Joshic', preview.json()['list'])

        Votes.objects.create(voter=voter, position=position, candidate=candidate)
        voter.voted = True
        voter.save()
        result_page = self.client.get(reverse('voterDashboard'))
        self.assertEqual(result_page.status_code, 200)
        self.assertContains(result_page, 'You have already voted for this election!')
        self.assertContains(result_page, 'Daniel Joshic')
        self.assertContains(result_page, 'cdn.tailwindcss.com')
        self.assertNotContains(result_page, 'AdminLTE')

    def test_poll_timer_actions_persist_and_render_across_pages(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            timer_path = os.path.join(tmpdir, 'election_timer.json')
            with override_settings(ELECTION_TIMER_PATH=timer_path):
                # Set custom 2h 30m countdown via AJAX
                resp_set = self.client.post(
                    reverse('update_poll_timer'),
                    {'action': 'set', 'hours': '2', 'minutes': '30'},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_set.status_code, 200)
                data = resp_set.json()
                self.assertTrue(data['ok'])
                self.assertEqual(data['timer']['status'], 'open')
                self.assertAlmostEqual(data['timer']['remaining_seconds'], 9000, delta=5)

                # Pause countdown
                resp_pause = self.client.post(
                    reverse('update_poll_timer'),
                    {'action': 'pause'},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_pause.status_code, 200)
                self.assertEqual(resp_pause.json()['timer']['status'], 'paused')

                # Verify paused status renders on dashboard
                dash = self.client.get(reverse('adminDashboard'))
                self.assertContains(dash, 'Polls Paused')
                self.assertContains(dash, 'Time Remaining Until Polls Close')
                self.assertContains(dash, 'data-timer-hours')

                # Extend by 30 minutes (resumes open state)
                resp_extend = self.client.post(
                    reverse('update_poll_timer'),
                    {'action': 'extend', 'extend_minutes': '30'},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_extend.status_code, 200)
                self.assertEqual(resp_extend.json()['timer']['status'], 'open')
                self.assertGreaterEqual(resp_extend.json()['timer']['remaining_seconds'], 10700)

                # Close polls
                resp_close = self.client.post(
                    reverse('update_poll_timer'),
                    {'action': 'close'},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_close.status_code, 200)
                self.assertEqual(resp_close.json()['timer']['status'], 'closed')
                self.assertEqual(resp_close.json()['timer']['remaining_seconds'], 0)

                # Verify non-admin voters cannot modify the poll timer
                User = get_user_model()
                voter_user = User.objects.create_user(
                    email='timer-check-voter@example.com',
                    password='Safe-voter-password-2026',
                )
                Voter.objects.create(admin=voter_user, phone='07000000888')
                self.client.force_login(voter_user)
                forbidden = self.client.post(
                    reverse('update_poll_timer'),
                    {'action': 'resume'},
                )
                self.assertEqual(forbidden.status_code, 302)
