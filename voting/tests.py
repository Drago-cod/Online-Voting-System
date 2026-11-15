from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .forms import VoterForm
from .models import Voter, Votes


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
            data={'phone': '12345678902'},
            files={
                'registration_card': SimpleUploadedFile(
                    'registration.pdf', b'%PDF-1.4 registration'),
                'student_id_document': SimpleUploadedFile(
                    'student-id.pdf', b'%PDF-1.4 student id'),
            },
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_registration_creates_pending_voter_with_uploaded_documents(self):
        documents = {
            'registration_card': SimpleUploadedFile(
                'registration.pdf', b'%PDF-1.4 current registration'),
            'student_id_document': SimpleUploadedFile(
                'student-id.pdf', b'%PDF-1.4 student id'),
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
                    'email': 'new-student@example.com',
                    'password': 'Doc-Verify-Student-2026!',
                    'phone': '12345678902',
                    **documents,
                },
            )

        self.assertRedirects(response, reverse('account_login'))
        voter = Voter.objects.get(admin__email='new-student@example.com')
        self.assertEqual(voter.verification_status, Voter.VERIFICATION_PENDING)
        self.assertTrue(voter.registration_card.name.endswith('registration.pdf'))
        self.assertTrue(voter.student_id_document.name.endswith('student-id.pdf'))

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
