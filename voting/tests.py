import os
import re
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from .forms import VoterForm
from .models import Candidate, Position, Voter, Votes
from .timer_utils import update_poll_timer_state


class StudentEligibilityTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email='student@example.com',
            password='Safe-test-password-2026',
        )
        self.voter = Voter.objects.create(
            admin=self.user,
            phone='12345678901',
        )

    def test_registration_requires_both_student_documents(self):
        form = VoterForm(data={'phone': '12345678902'})

        self.assertFalse(form.is_valid())
        self.assertIn('registration_card', form.errors)
        self.assertIn('student_id_document', form.errors)

    def test_registration_rejects_files_with_disallowed_extensions(self):
        form = VoterForm(
            data={'phone': '12345678902'},
            files={
                'registration_card': SimpleUploadedFile(
                    'registration.exe', b'not a document'),
                'student_id_document': SimpleUploadedFile(
                    'student-id.pdf', b'%PDF-1.4 test document'),
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn('registration_card', form.errors)

    def test_registration_accepts_valid_pdf_documents(self):
        form = VoterForm(
            data={
                'student_id_number': '22/BCC/BU/R/0101',
                'phone': '12345678902',
            },
            files={
                'registration_card': SimpleUploadedFile(
                    'registration.pdf', b'%PDF-1.4 registration unique doc'),
                'student_id_document': SimpleUploadedFile(
                    'student-id.pdf', b'%PDF-1.4 student id unique doc'),
            },
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_registration_creates_pending_voter_with_uploaded_documents(self):
        documents = {
            'registration_card': SimpleUploadedFile(
                'registration.pdf', b'%PDF-1.4 current registration for jordan'),
            'student_id_document': SimpleUploadedFile(
                'student-id.pdf', b'%PDF-1.4 student id for jordan'),
        }

        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            response = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'Jordan',
                    'last_name': 'Student',
                    'email': 'new-student@university.edu',
                    'password': 'Doc-Verify-Student-2026!',
                    'student_id_number': '22/BCC/BU/R/0102',
                    'phone': '12345678902',
                    **documents,
                },
            )

        self.assertRedirects(response, reverse('account_login'))
        voter = Voter.objects.get(admin__email='new-student@university.edu')
        self.assertEqual(voter.verification_status, Voter.VERIFICATION_PENDING)
        self.assertFalse(voter.email_verified)
        self.assertEqual(voter.student_id_number, '22/BCC/BU/R/0102')
        self.assertTrue(voter.registration_card.name.endswith('registration.pdf'))
        self.assertTrue(voter.student_id_document.name.endswith('student-id.pdf'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('/verify-email/', mail.outbox[0].body)

    def test_pending_voter_cannot_open_or_submit_ballot(self):
        self.client.force_login(self.user)

        ballot_response = self.client.get(reverse('show_ballot'))
        submit_response = self.client.post(
            reverse('submit_ballot'), {'candidate': '1'})
        verification_response = self.client.get(reverse('voterDashboard'))

        self.assertRedirects(ballot_response, reverse('voterDashboard'))
        self.assertRedirects(submit_response, reverse('voterDashboard'))
        self.assertContains(verification_response, '/voting/documents/upload/')
        self.assertContains(verification_response, 'Current registration card')
        self.assertContains(
            verification_response,
            'Upload your current registration card and student ID to request review.',
        )
        self.assertNotContains(
            verification_response,
            'Your current registration card and student ID have been submitted.',
        )
        self.assertEqual(Votes.objects.filter(voter=self.voter).count(), 0)

    def test_approved_voter_can_open_ballot(self):
        self.voter.verification_status = Voter.VERIFICATION_APPROVED
        self.voter.verified = True
        self.voter.otp = '0000'
        self.voter.save()
        self.client.force_login(self.user)

        response = self.client.get(reverse('show_ballot'))

        self.assertEqual(response.status_code, 200)

    def test_admin_can_approve_submitted_documents(self):
        self.voter.registration_card.name = 'registration-card.pdf'
        self.voter.student_id_document.name = 'student-id.pdf'
        self.voter.save()
        admin = get_user_model().objects.create_user(
            email='admin@example.com',
            password='Safe-admin-password-2026',
            user_type='1',
            is_staff=True,
        )
        self.client.force_login(admin)

        with patch(
            'django.core.files.storage.FileSystemStorage.exists',
            return_value=True,
        ):
            review_page = self.client.get(reverse('studentVerifications'))
            response = self.client.post(
                reverse('reviewStudentVerification', args=[self.voter.pk]),
                {'action': 'approve'},
            )

        self.voter.refresh_from_db()
        self.assertEqual(review_page.status_code, 200)
        self.assertContains(review_page, 'Download card')
        self.assertRedirects(response, reverse('studentVerifications'))
        self.assertEqual(
            self.voter.verification_status, Voter.VERIFICATION_APPROVED)
        self.assertEqual(self.voter.verification_reviewed_by, admin)

    def test_student_cannot_access_admin_document_review(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse('studentVerifications'))
        document_response = self.client.get(reverse(
            'studentVerificationDocument',
            args=[self.voter.pk, 'registration-card'],
        ))

        self.assertRedirects(response, reverse('voterDashboard'))
        self.assertRedirects(document_response, reverse('voterDashboard'))

    def test_admin_can_download_documents_as_attachments(self):
        from io import BytesIO

        self.voter.registration_card.name = 'registration-card.pdf'
        self.voter.student_id_document.name = 'student-id.pdf'
        self.voter.save()
        admin = get_user_model().objects.create_user(
            email='reviewer@example.com',
            password='Safe-reviewer-password-2026',
            user_type='1',
            is_staff=True,
        )
        self.client.force_login(admin)

        with patch(
            'django.core.files.storage.FileSystemStorage.exists',
            return_value=True,
        ), patch(
            'django.core.files.storage.FileSystemStorage.open',
            return_value=BytesIO(b'%PDF-1.4 test document'),
        ):
            response = self.client.get(reverse(
                'studentVerificationDocument',
                args=[self.voter.pk, 'registration-card'],
            ))
            content = b''.join(response.streaming_content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(content, b'%PDF-1.4 test document')
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(response['Content-Type'], 'application/octet-stream')

    def test_rejected_voter_can_resubmit_both_documents(self):
        self.voter.verification_status = Voter.VERIFICATION_REJECTED
        self.voter.verification_note = 'Please provide current documents.'
        self.voter.save()
        self.client.force_login(self.user)
        documents = {
            'registration_card': SimpleUploadedFile(
                'registration.pdf', b'%PDF-1.4 current registration'),
            'student_id_document': SimpleUploadedFile(
                'student-id.pdf', b'%PDF-1.4 current student id'),
        }

        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            response = self.client.post(
                reverse('uploadStudentDocuments'),
                documents,
            )

        self.voter.refresh_from_db()
        self.assertRedirects(response, reverse('voterDashboard'))
        self.assertEqual(self.voter.verification_status, Voter.VERIFICATION_PENDING)
        self.assertEqual(self.voter.verification_note, '')

    def test_existing_pending_voter_can_upload_missing_documents(self):
        self.client.force_login(self.user)
        documents = {
            'registration_card': SimpleUploadedFile(
                'registration.pdf', b'%PDF-1.4 current registration'),
            'student_id_document': SimpleUploadedFile(
                'student-id.pdf', b'%PDF-1.4 current student id'),
        }

        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            response = self.client.post(
                reverse('uploadStudentDocuments'),
                documents,
            )

        self.voter.refresh_from_db()
        self.assertRedirects(response, reverse('voterDashboard'))
        self.assertTrue(self.voter.registration_card.name)
        self.assertTrue(self.voter.student_id_document.name)
        self.assertEqual(self.voter.verification_status, Voter.VERIFICATION_PENDING)


class ElectionIntegritySecurityTests(TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.timer_path = os.path.join(self.tmpdir.name, 'election_timer.json')
        self.settings_override = override_settings(
            ELECTION_TIMER_PATH=self.timer_path,
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.addCleanup(self.tmpdir.cleanup)

        User = get_user_model()
        self.admin = User.objects.create_superuser(
            email='commission-admin@university.edu',
            password='Admin-Password-2026!',
        )
        self.position = Position.objects.create(
            name='Guild President', max_vote=1, priority=1)
        self.cand1 = Candidate.objects.create(
            fullname='Daniel Joshic', bio='Integrity', position=self.position)
        self.cand2 = Candidate.objects.create(
            fullname='Nantege Babrah', bio='Progress', position=self.position)

        self.voter_user = User.objects.create_user(
            email='realstudent@university.edu',
            password='Voter-Password-2026!',
            first_name='Alice',
            last_name='Muwanga',
        )
        self.voter = Voter.objects.create(
            admin=self.voter_user,
            phone='0701111222',
            student_id_number='22/BCC/BU/R/0501',
            verification_status=Voter.VERIFICATION_APPROVED,
            email_verified=True,
            verified=True,
            otp='0000',
        )

    def test_closing_or_pausing_polls_blocks_all_voting_endpoints(self):
        # Admin closes polls
        update_poll_timer_state('close')
        self.client.force_login(self.voter_user)

        dash = self.client.get(reverse('voterDashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'Polls Are Currently Closed')

        ballot = self.client.get(reverse('show_ballot'))
        self.assertRedirects(ballot, reverse('voterDashboard'))

        preview = self.client.post(
            reverse('preview_vote'),
            {'guild-president': str(self.cand1.id)},
        )
        self.assertEqual(preview.status_code, 403)
        self.assertTrue(preview.json()['error'])

        submit = self.client.post(
            reverse('submit_ballot'),
            {'guild-president': str(self.cand1.id)},
        )
        self.assertRedirects(submit, reverse('voterDashboard'))
        self.assertEqual(Votes.objects.count(), 0)
        self.voter.refresh_from_db()
        self.assertFalse(self.voter.voted)

        # Admin pauses polls — still blocked
        update_poll_timer_state('set', hours=1, minutes=0)
        update_poll_timer_state('pause')
        dash_paused = self.client.get(reverse('voterDashboard'))
        self.assertContains(dash_paused, 'Voting Is Temporarily Paused')
        submit_paused = self.client.post(
            reverse('submit_ballot'),
            {'guild-president': str(self.cand1.id)},
        )
        self.assertRedirects(submit_paused, reverse('voterDashboard'))
        self.assertEqual(Votes.objects.count(), 0)

    def test_one_time_voting_sends_confirmation_email_and_blocks_repeat_votes(self):
        update_poll_timer_state('set', hours=2, minutes=0)
        self.client.force_login(self.voter_user)

        first_submit = self.client.post(
            reverse('submit_ballot'),
            {'guild-president': str(self.cand1.id)},
        )
        self.assertRedirects(first_submit, reverse('voterDashboard'))
        self.voter.refresh_from_db()
        self.assertTrue(self.voter.voted)
        self.assertTrue(self.voter.vote_receipt_code.startswith('OVS-'))
        self.assertEqual(Votes.objects.filter(voter=self.voter).count(), 1)

        # Real vote confirmation notification email sent to voter's functional email
        self.assertEqual(len(mail.outbox), 1)
        confirmation = mail.outbox[0]
        self.assertEqual(confirmation.to, ['realstudent@university.edu'])
        self.assertIn(self.voter.vote_receipt_code, confirmation.subject)
        self.assertIn(self.voter.vote_receipt_code, confirmation.body)

        # Repeat ballot POST is completely blocked
        second_submit = self.client.post(
            reverse('submit_ballot'),
            {'guild-president': str(self.cand2.id)},
        )
        self.assertRedirects(second_submit, reverse('voterDashboard'))
        self.assertEqual(Votes.objects.filter(voter=self.voter).count(), 1)
        self.assertEqual(
            Votes.objects.get(voter=self.voter).candidate_id, self.cand1.id)

        # Database unique constraint also rejects duplicate vote rows directly
        with self.assertRaises(IntegrityError), transaction.atomic():
            Votes.objects.create(
                voter=self.voter,
                position=self.position,
                candidate=self.cand2,
            )

        # Even after admin closes polls, voter can still see their official receipt
        update_poll_timer_state('close')
        receipt_page = self.client.get(reverse('voterDashboard'))
        self.assertEqual(receipt_page.status_code, 200)
        self.assertContains(receipt_page, self.voter.vote_receipt_code)
        self.assertContains(receipt_page, 'realstudent@university.edu')

    def test_email_verification_required_before_voting_and_blocks_disposable_and_aliases(self):
        # Disposable email domain rejected
        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            bad_email_resp = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'Temp',
                    'last_name': 'User',
                    'email': 'fake@mailinator.com',
                    'password': 'Strong-Password-2026!',
                    'student_id_number': '22/BCC/BU/R/0901',
                    'phone': '0709999888',
                    'registration_card': SimpleUploadedFile('r1.pdf', b'%PDF-1.4 reg-disposable'),
                    'student_id_document': SimpleUploadedFile('i1.pdf', b'%PDF-1.4 id-disposable'),
                },
            )
        self.assertEqual(bad_email_resp.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(email='fake@mailinator.com').exists()
        )

        # Valid registration sends email verification link
        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            reg_resp = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'Grace',
                    'last_name': 'Hopper',
                    'email': 'grace.hopper@gmail.com',
                    'password': 'Strong-Password-2026!',
                    'student_id_number': '22/BCC/BU/R/0601',
                    'phone': '0702222333',
                    'registration_card': SimpleUploadedFile('r2.pdf', b'%PDF-1.4 grace-reg-card'),
                    'student_id_document': SimpleUploadedFile('i2.pdf', b'%PDF-1.4 grace-student-id'),
                },
            )
        self.assertRedirects(reg_resp, reverse('account_login'))
        grace_voter = Voter.objects.get(admin__email='grace.hopper@gmail.com')
        self.assertFalse(grace_voter.email_verified)
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(r'/verify-email/[^\s]+/', mail.outbox[0].body)
        self.assertIsNotNone(match)

        # Even if admin approves documents, unverified email cannot vote
        grace_voter.verification_status = Voter.VERIFICATION_APPROVED
        grace_voter.save()
        self.client.force_login(grace_voter.admin)
        blocked = self.client.get(reverse('show_ballot'))
        self.assertRedirects(blocked, reverse('voterDashboard'))

        # Clicking signed verification link unlocks email_verified
        verify_resp = self.client.get(match.group(0))
        self.assertEqual(verify_resp.status_code, 302)
        grace_voter.refresh_from_db()
        self.assertTrue(grace_voter.email_verified)

        # Gmail dot/+tag alias duplicate registration is blocked
        self.client.logout()
        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            alias_resp = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'Grace',
                    'last_name': 'Alias',
                    'email': 'gracehopper+second@gmail.com',
                    'password': 'Strong-Password-2026!',
                    'student_id_number': '22/BCC/BU/R/0699',
                    'phone': '0702222444',
                    'registration_card': SimpleUploadedFile('r3.pdf', b'%PDF-1.4 alias-reg-card'),
                    'student_id_document': SimpleUploadedFile('i3.pdf', b'%PDF-1.4 alias-student-id'),
                },
            )
        self.assertEqual(alias_resp.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(email='gracehopper+second@gmail.com').exists()
        )

    def test_anti_forgery_blocks_duplicate_student_id_and_reused_documents(self):
        # 1. Same file uploaded for both registration card and student ID -> blocked
        same_bytes = b'%PDF-1.4 identical-forged-document'
        form_same = VoterForm(
            data={'student_id_number': '22/BCC/BU/R/0701', 'phone': '0703333111'},
            files={
                'registration_card': SimpleUploadedFile('a.pdf', same_bytes),
                'student_id_document': SimpleUploadedFile('b.pdf', same_bytes),
            },
        )
        self.assertFalse(form_same.is_valid())

        # 2. Same Student ID with altered dashes/casing (impersonation / duplicate) -> blocked
        form_dup_id = VoterForm(
            data={'student_id_number': '22-bcc-bu-r-0501', 'phone': '0703333222'},
            files={
                'registration_card': SimpleUploadedFile('c.pdf', b'%PDF-1.4 unique-c'),
                'student_id_document': SimpleUploadedFile('d.pdf', b'%PDF-1.4 unique-d'),
            },
        )
        self.assertFalse(form_dup_id.is_valid())
        self.assertIn('student_id_number', form_dup_id.errors)

        # 3. Register one student legitimately, then try registering a second account reusing their ID document -> blocked!
        doc_reg = b'%PDF-1.4 legitimate-student-reg-doc'
        doc_id = b'%PDF-1.4 legitimate-student-id-doc'
        with patch(
            'voting.storage.PrivateDocumentStorage.save',
            side_effect=lambda name, content, max_length=None: name,
        ):
            ok_resp = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'First',
                    'last_name': 'Student',
                    'email': 'first.student@university.edu',
                    'password': 'Strong-Password-2026!',
                    'student_id_number': '22/BCC/BU/R/0801',
                    'phone': '0704444111',
                    'registration_card': SimpleUploadedFile('reg.pdf', doc_reg),
                    'student_id_document': SimpleUploadedFile('id.pdf', doc_id),
                },
            )
            self.assertRedirects(ok_resp, reverse('account_login'))

            # Forger tries to reuse first student's ID PDF with a new email/ID/phone
            reused_resp = self.client.post(
                reverse('account_register'),
                {
                    'first_name': 'Impersonator',
                    'last_name': 'Account',
                    'email': 'impersonator@university.edu',
                    'password': 'Strong-Password-2026!',
                    'student_id_number': '22/BCC/BU/R/0802',
                    'phone': '0704444222',
                    'registration_card': SimpleUploadedFile('other-reg.pdf', b'%PDF-1.4 brand-new-reg'),
                    'student_id_document': SimpleUploadedFile('stolen-id.pdf', doc_id),
                },
            )
        self.assertEqual(reused_resp.status_code, 200)
        self.assertFalse(
            get_user_model().objects.filter(email='impersonator@university.edu').exists()
        )
