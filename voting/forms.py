from django import forms
from django.db.models import Q

from .models import Candidate, Position, Voter
from .validators import (
    compute_file_sha256,
    normalize_phone,
    normalize_student_id,
    validate_student_id_number,
)
from account.forms import FormSettings


def _validate_unique_documents(cleaned_data, instance_pk):
    reg_file = cleaned_data.get('registration_card')
    id_file = cleaned_data.get('student_id_document')

    reg_hash = None
    id_hash = None

    if reg_file and hasattr(reg_file, 'read') and hasattr(reg_file, 'chunks'):
        reg_hash = compute_file_sha256(reg_file)
    if id_file and hasattr(id_file, 'read') and hasattr(id_file, 'chunks'):
        id_hash = compute_file_sha256(id_file)

    if reg_hash and id_hash and reg_hash == id_hash:
        raise forms.ValidationError(
            "Your registration card and student ID must be two different documents. "
            "Uploading the same file for both is not allowed."
        )

    other_voters = Voter.objects.all()
    if instance_pk is not None:
        other_voters = other_voters.exclude(pk=instance_pk)

    if reg_hash and other_voters.filter(
        Q(registration_card_hash=reg_hash) | Q(student_id_hash=reg_hash)
    ).exists():
        raise forms.ValidationError(
            "This registration card document has already been submitted by another registered voter. "
            "Using another student's document is prohibited."
        )

    if id_hash and other_voters.filter(
        Q(registration_card_hash=id_hash) | Q(student_id_hash=id_hash)
    ).exists():
        raise forms.ValidationError(
            "This student ID document has already been submitted by another registered voter. "
            "Using another student's identity document is prohibited."
        )

    return reg_hash, id_hash


class VoterForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(VoterForm, self).__init__(*args, **kwargs)
        self._computed_reg_hash = None
        self._computed_id_hash = None
        self.fields['student_id_number'].widget.attrs.setdefault(
            'placeholder', 'e.g. 22/BCC/BU/R/0001'
        )
        self.fields['phone'].widget.attrs.setdefault(
            'placeholder', 'e.g. 0701234567'
        )
        if self.instance.pk is None:
            self.fields['student_id_number'].required = True
            self.fields['registration_card'].required = True
            self.fields['student_id_document'].required = True

    def clean_phone(self):
        raw_phone = normalize_phone(self.cleaned_data.get('phone'))
        if len(raw_phone.lstrip('+')) < 7:
            raise forms.ValidationError("Enter a valid phone number.")
        qs = Voter.objects.all()
        if self.instance.pk is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.filter(phone=raw_phone).exists():
            raise forms.ValidationError(
                "This phone number is already linked to another registered voter."
            )
        return raw_phone

    def clean_student_id_number(self):
        raw = (self.cleaned_data.get('student_id_number') or '').strip().upper()
        if not raw:
            if self.instance.pk is None:
                raise forms.ValidationError(
                    "Enter your official Student ID / registration number."
                )
            return None
        validate_student_id_number(raw)
        normalized = normalize_student_id(raw)
        qs = Voter.objects.all()
        if self.instance.pk is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.filter(
            Q(student_id_normalized=normalized) | Q(student_id_number__iexact=raw)
        ).exists():
            raise forms.ValidationError(
                "This Student ID number is already registered. Each student may only register once."
            )
        return raw

    def clean(self):
        cleaned_data = super().clean()
        reg_hash, id_hash = _validate_unique_documents(cleaned_data, self.instance.pk)
        self._computed_reg_hash = reg_hash
        self._computed_id_hash = id_hash
        return cleaned_data

    def save(self, commit=True):
        voter = super().save(commit=False)
        if self._computed_reg_hash:
            voter.registration_card_hash = self._computed_reg_hash
        if self._computed_id_hash:
            voter.student_id_hash = self._computed_id_hash
        if commit:
            voter.save()
        return voter

    class Meta:
        model = Voter
        fields = ['student_id_number', 'phone', 'registration_card', 'student_id_document']


class StudentDocumentsForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(StudentDocumentsForm, self).__init__(*args, **kwargs)
        self._computed_reg_hash = None
        self._computed_id_hash = None
        self.fields['registration_card'].required = True
        self.fields['student_id_document'].required = True

    def clean(self):
        cleaned_data = super().clean()
        reg_hash, id_hash = _validate_unique_documents(cleaned_data, self.instance.pk)
        self._computed_reg_hash = reg_hash
        self._computed_id_hash = id_hash
        return cleaned_data

    def save(self, commit=True):
        voter = super().save(commit=False)
        if self._computed_reg_hash:
            voter.registration_card_hash = self._computed_reg_hash
        if self._computed_id_hash:
            voter.student_id_hash = self._computed_id_hash
        if commit:
            voter.save()
        return voter

    class Meta:
        model = Voter
        fields = ['registration_card', 'student_id_document']


class PositionForm(FormSettings):
    class Meta:
        model = Position
        fields = ['name', 'max_vote']


class CandidateForm(FormSettings):
    class Meta:
        model = Candidate
        fields = ['fullname', 'bio', 'position', 'photo']
