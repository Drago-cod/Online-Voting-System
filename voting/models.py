from django.conf import settings
from django.db import models
from account.models import CustomUser
from .storage import PrivateDocumentStorage
from .validators import validate_student_document
# Create your models here.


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
    phone = models.CharField(max_length=11, unique=True)  # Used for OTP
    otp = models.CharField(max_length=10, null=True)
    verified = models.BooleanField(default=False)
    voted = models.BooleanField(default=False)
    otp_sent = models.IntegerField(default=0)  # Control how many OTPs are sent
    registration_card = models.FileField(
        storage=private_document_storage,
        upload_to='verification_documents/registration_cards/',
        validators=[validate_student_document],
        blank=True,
        verbose_name='Current registration card',
        help_text='Upload a current JPG, PNG, or PDF image, up to 5 MB.',
    )
    student_id_document = models.FileField(
        storage=private_document_storage,
        upload_to='verification_documents/student_ids/',
        validators=[validate_student_document],
        blank=True,
        verbose_name='Student ID',
        help_text='Upload a JPG, PNG, or PDF image, up to 5 MB.',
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
