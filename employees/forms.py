from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db import transaction

from .models import WHATSAPP_PHONE_ERROR, Employee, whatsapp_number

User = get_user_model()


class LoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": (
            "Wrong username or password, or the account is not active. "
            "New accounts must be approved by a manager first."
        ),
    }


class RegistrationForm(UserCreationForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    department = forms.CharField(max_length=100)
    job_title = forms.CharField(max_length=100)
    phone = forms.CharField(max_length=20, required=False)
    whatsapp_opt_in = forms.BooleanField(
        label="Send my task alerts on WhatsApp", required=False,
        help_text="Uses the phone number above. Task names and due dates are sent through WhatsApp.",
    )

    field_order = [
        "first_name", "last_name", "email", "department", "job_title", "phone",
        "whatsapp_opt_in", "username",
    ]

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        data = super().clean()
        if data.get("whatsapp_opt_in") and not whatsapp_number(data.get("phone", "")):
            self.add_error("phone", WHATSAPP_PHONE_ERROR)
        return data

    @transaction.atomic
    def register(self, active):
        """Create the account; inactive accounts wait for a manager's approval."""
        self.instance.is_active = active
        user = self.save()
        for name in ("department", "job_title", "phone", "whatsapp_opt_in"):
            setattr(user.employee, name, self.cleaned_data[name])
        user.employee.save()
        return user


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = [
            "department", "job_title", "phone", "whatsapp_opt_in", "external_id", "role",
            "can_assign_tasks",
        ]

    def __init__(self, *args, editor, **kwargs):
        super().__init__(*args, **kwargs)
        if not editor.is_superuser:
            del self.fields["role"], self.fields["can_assign_tasks"]
