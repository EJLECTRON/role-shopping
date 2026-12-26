from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from .models import Item, ShoppingList, Sublist


class UsernameField(forms.RegexField):
    def __init__(self):
        super().__init__(
            regex=r"^[a-zA-Z0-9._-]+$",
            max_length=32,
            widget=forms.TextInput(attrs={"autocomplete": "username"}),
            error_messages={"invalid": "Use letters A–Z, numbers, dots, underscores or hyphens."},
        )

    def to_python(self, value):
        return super().to_python(value).lower()


class SignupForm(UserCreationForm):
    username = UsernameField()


class LoginForm(AuthenticationForm):
    username = UsernameField()


class ListForm(forms.ModelForm):
    class Meta:
        model = ShoppingList
        fields = ["name"]


class SublistForm(forms.ModelForm):
    class Meta:
        model = Sublist
        fields = ["name"]


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        fields = ["name"]


class ShareForm(forms.Form):
    username = UsernameField()

    def clean_username(self):
        try:
            return User.objects.get(username=self.cleaned_data["username"], is_active=True)
        except User.DoesNotExist:
            raise forms.ValidationError("Check the username. They need a Tote account first.")
