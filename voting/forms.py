from django import forms
from .models import *
from account.forms import FormSettings


class VoterForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(VoterForm, self).__init__(*args, **kwargs)
        if self.instance.pk is None:
            self.fields['registration_card'].required = True
            self.fields['student_id_document'].required = True

    class Meta:
        model = Voter
        fields = ['phone', 'registration_card', 'student_id_document']


class StudentDocumentsForm(FormSettings):
    def __init__(self, *args, **kwargs):
        super(StudentDocumentsForm, self).__init__(*args, **kwargs)
        self.fields['registration_card'].required = True
        self.fields['student_id_document'].required = True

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
