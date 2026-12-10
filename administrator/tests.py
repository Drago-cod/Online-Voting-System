from django.contrib.auth import get_user_model
from django.test import TestCase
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
