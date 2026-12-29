from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from portal.models import ItemReport, StudentProfile
from portal.services import ImageValidationError, sanitize_image_upload

User = get_user_model()


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.FileField):
    widget = MultiFileInput

    def clean(self, data, initial=None):
        if not data:
            raise ValidationError("Upload at least one clear photo.")
        files = data if isinstance(data, (list, tuple)) else [data]
        if len(files) > 5:
            raise ValidationError("Upload no more than five photos per report.")
        try:
            return [sanitize_image_upload(upload) for upload in files]
        except ImageValidationError as error:
            raise ValidationError(str(error)) from error


class StudentRegistrationForm(forms.Form):
    full_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    usn = forms.CharField(max_length=20)
    department = forms.CharField(max_length=80)
    year_of_study = forms.ChoiceField(choices=StudentProfile.YEAR_CHOICES)
    password1 = forms.CharField(widget=forms.PasswordInput, min_length=8)
    password2 = forms.CharField(widget=forms.PasswordInput, min_length=8)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().casefold()
        domain = settings.COLLEGE_EMAIL_DOMAIN
        if domain and email.rsplit("@", 1)[-1] != domain:
            raise ValidationError(f"Use your college email address ending in @{domain}.")
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account already uses this email.")
        if User.objects.filter(username__iexact=email).exists():
            raise ValidationError("An account already uses this email.")
        return email

    def clean_usn(self):
        usn = self.cleaned_data["usn"].strip().upper()
        if StudentProfile.objects.filter(usn__iexact=usn).exists():
            raise ValidationError("This USN is already registered.")
        return usn

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get("password1")
        confirm = cleaned.get("password2")
        if password and confirm and password != confirm:
            self.add_error("password2", "The passwords do not match.")
        elif password:
            candidate = User(
                username=cleaned.get("email", ""),
                email=cleaned.get("email", ""),
                first_name=(cleaned.get("full_name", "").split(" ", 1) or [""])[0],
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as error:
                self.add_error("password1", error)
        return cleaned


class ResendVerificationForm(forms.Form):
    email = forms.EmailField()

    def clean_email(self):
        return self.cleaned_data["email"].strip().casefold()


class ItemReportForm(forms.ModelForm):
    images = MultipleImageField()

    class Meta:
        model = ItemReport
        fields = [
            "name",
            "category",
            "description",
            "location",
            "event_date",
            "color",
            "brand",
            "identifying_details",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "identifying_details": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Private: keep a distinctive detail for verification.",
                }
            ),
            "event_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean_event_date(self):
        event_date = self.cleaned_data["event_date"]
        if event_date > timezone.localdate():
            raise ValidationError("The item date cannot be in the future.")
        return event_date


class ClaimRequestForm(forms.Form):
    identifying_information = forms.CharField(
        min_length=20,
        max_length=2000,
        widget=forms.Textarea(
            attrs={
                "rows": 5,
                "placeholder": "Describe a private detail that proves the item is yours.",
            }
        ),
        help_text="Only college staff reviewing your claim can see this information.",
    )
