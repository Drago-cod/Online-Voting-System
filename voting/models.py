from django.conf import settings
from django.db import models
from account.models import CustomUser
from .storage import PrivateDocumentStorage
from .validators import (
    normalize_student_id,
    validate_student_document,
    validate_student_id_number,
)


private_document_storage = PrivateDocumentStorage()


class Voter(models.Model):
    VERIFICATION_PENDING = 'pending'
    VERIFICATION_APPROVED = 'approved'
    VERIFICATION_REJECTED = 'rejected'
    VERIFICATION_STATUS_CHOICES = (
        (VERIFICATION_PENDING, 'Pending review'),
        (VERIFICATION_APPROVED, 'Approved'),
        (VERIFICATION_REJECTED, 'Rejected'),
    )

    admin = models.OneToOneField(CustomUser, on_delete=models.CASCADE)
    phone = models.CharField(max_length=15, unique=True)  # Used for OTP
    student_id_number = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        validators=[validate_student_id_number],
        verbose_name='Student ID number',
        help_text='Official university student/registration number (one registration per student).',
    )
    student_id_normalized = models.CharField(
        max_length=40,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )
    otp = models.CharField(max_length=10, null=True, blank=True)
    verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=True)
    voted = models.BooleanField(default=False)
    voted_at = models.DateTimeField(null=True, blank=True)
    vote_receipt_code = models.CharField(max_length=40, blank=True, default='')
    otp_sent = models.IntegerField(default=0)  # Control how many OTPs are sent
    registration_card = models.FileField(
        storage=private_document_storage,
        upload_to='verification_documents/registration_cards/',
        validators=[validate_student_document],
        blank=True,
        verbose_name='Current registration card',
        help_text='Upload a current JPG, PNG, or PDF image, up to 5 MB.',
    )
    registration_card_hash = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )
    student_id_document = models.FileField(
        storage=private_document_storage,
        upload_to='verification_documents/student_ids/',
        validators=[validate_student_document],
        blank=True,
        verbose_name='Student ID',
        help_text='Upload a JPG, PNG, or PDF image, up to 5 MB.',
    )
    student_id_hash = models.CharField(
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )
    verification_status = models.CharField(
        max_length=10,
        choices=VERIFICATION_STATUS_CHOICES,
        default=VERIFICATION_PENDING,
    )
    verification_note = models.TextField(blank=True)
    verification_reviewed_at = models.DateTimeField(null=True, blank=True)
    verification_reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reviewed_voter_documents',
    )

    def save(self, *args, **kwargs):
        if self.student_id_number:
            cleaned = self.student_id_number.strip().upper()
            self.student_id_number = cleaned
            self.student_id_normalized = normalize_student_id(cleaned) or None
        else:
            self.student_id_number = None
            self.student_id_normalized = None

        if not self.registration_card_hash:
            self.registration_card_hash = None
        if not self.student_id_hash:
            self.student_id_hash = None

        super().save(*args, **kwargs)

    def __str__(self):
        return self.admin.last_name + ", " + self.admin.first_name


class Position(models.Model):
    name = models.CharField(max_length=50, unique=True)
    max_vote = models.IntegerField()
    priority = models.IntegerField()

    def __str__(self):
        return self.name


class Candidate(models.Model):
    fullname = models.CharField(max_length=50)
    photo = models.ImageField(upload_to="candidates")
    bio = models.TextField()
    position = models.ForeignKey(Position, on_delete=models.CASCADE)

    def __str__(self):
        return self.fullname


class Votes(models.Model):
    voter = models.ForeignKey(Voter, on_delete=models.CASCADE)
    position = models.ForeignKey(Position, on_delete=models.CASCADE)
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE)
    cast_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['voter', 'position'],
                name='unique_vote_per_voter_position',
            ),
        ]
