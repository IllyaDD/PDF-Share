from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Submit
from django import forms
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.utils.translation import gettext_lazy as _

from .models import User


class RegistrationForm(UserCreationForm):

    email = forms.EmailField(
        label="Email",
        help_text=_("На цю адресу зіставляється акаунт при вході через Google."),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Вбудована підказка Django («150 символів або менше…») лише захаращує форму;
        # про недозволені символи й довжину скаже помилка валідатора.
        self.fields["username"].help_text = ""
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "username",
            "email",
            "password1",
            "password2",
            Submit("submit", _("Зареєструватися"), css_class="btn btn-primary w-100 mt-3"),
        )


class LoginForm(AuthenticationForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "username",
            "password",
            Submit("submit", _("Увійти"), css_class="btn btn-primary w-100 mt-3"),
        )


class ProfileForm(forms.ModelForm):

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "username",
            "first_name",
            "last_name",
            "email",
            Submit("submit", _("Зберегти"), css_class="btn btn-primary mt-3"),
        )
        # Як у RegistrationForm: без вбудованої підказки Django про 150 символів.
        self.fields["username"].help_text = ""

    def save(self, commit=True):
        if "email" in self.changed_data:
            # Нову адресу ніхто не підтвердив — див. User.email_verified.
            self.instance.email_verified = False
        return super().save(commit)


class ResetRequestForm(PasswordResetForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "email",
            Submit("submit", _("Надіслати посилання"), css_class="btn btn-primary w-100 mt-3"),
        )


class ResetSetPasswordForm(SetPasswordForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "new_password1",
            "new_password2",
            Submit("submit", _("Зберегти пароль"), css_class="btn btn-primary w-100 mt-3"),
        )

    def save(self, commit=True):
        # Посилання прийшло листом на цю адресу — власність пошти доведена.
        self.user.email_verified = True
        return super().save(commit)


class ChangePasswordForm(PasswordChangeForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_method = "post"
        self.helper.layout = Layout(
            "old_password",
            "new_password1",
            "new_password2",
            Submit("submit", _("Змінити пароль"), css_class="btn btn-primary w-100 mt-3"),
        )
