from django import forms
from .models import *
from voting.validators import canonicalize_email, validate_real_email_domain


class FormSettings(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super(FormSettings, self).__init__(*args, **kwargs)
        for field in self.visible_fields():
            field.field.widget.attrs['class'] = 'form-control'


class CustomUserForm(FormSettings):
    email = forms.EmailField(
        required=True,
        help_text="Use your real, active email address to receive verification and vote confirmation.",
    )
    password = forms.CharField(widget=forms.PasswordInput)

    widget = {
        'password': forms.PasswordInput(),
    }

    def __init__(self, *args, **kwargs):
        super(CustomUserForm, self).__init__(*args, **kwargs)
        if kwargs.get('instance'):
            instance = kwargs.get('instance').__dict__
            self.fields['password'].required = False
            for field in CustomUserForm.Meta.fields:
                self.fields[field].initial = instance.get(field)
            if self.instance.pk is not None:
                self.fields['password'].widget.attrs['placeholder'] = "Fill this only if you wish to update password"
        else:
            self.fields['first_name'].required = True
            self.fields['last_name'].required = True

    def clean_email(self, *args, **kwargs):
        form_email = self.cleaned_data['email'].strip().lower()
        validate_real_email_domain(form_email)

        target_canonical = canonicalize_email(form_email)
        existing_qs = CustomUser.objects.all()
        if self.instance.pk is not None:
            existing_qs = existing_qs.exclude(pk=self.instance.pk)

        if existing_qs.filter(email__iexact=form_email).exists():
            raise forms.ValidationError(
                "This email address is already registered. Each voter may only register once."
            )

        for existing_email in existing_qs.values_list('email', flat=True):
            if canonicalize_email(existing_email) == target_canonical:
                raise forms.ValidationError(
                    "An account with this email address (or alias) is already registered."
                )

        return form_email

    def clean_password(self):
        password = self.cleaned_data.get("password", None)
        if self.instance.pk is not None:
            if not password:
                return self.instance.password

        return make_password(password)

    class Meta:
        model = CustomUser
        fields = ['last_name', 'first_name', 'email', 'password']
