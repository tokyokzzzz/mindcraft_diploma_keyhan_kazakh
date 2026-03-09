from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import FixedTask, FlexibleTask, PomodoroSession, WEEKDAY_CHOICES


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    agree_to_terms = forms.BooleanField(
        required=True,
        error_messages={'required': 'Тіркелу үшін шарттармен келісу қажет.'},
    )

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'
        # Checkbox needs its own widget class
        self.fields['agree_to_terms'].widget = forms.CheckboxInput(
            attrs={'class': 'form-check-input'}
        )


class FixedTaskForm(forms.ModelForm):
    # Override weekdays as checkboxes — stored as comma-separated string
    weekdays = forms.MultipleChoiceField(
        choices=WEEKDAY_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        label='Repeat on',
    )

    class Meta:
        model = FixedTask
        fields = ['title', 'description', 'weekdays', 'start_time', 'end_time']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'start_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Pre-select saved weekdays when editing
        if self.instance.pk and self.instance.weekdays:
            self.initial['weekdays'] = self.instance.get_weekdays_list()

    def clean_weekdays(self):
        selected = self.cleaned_data.get('weekdays', [])
        if not selected:
            raise forms.ValidationError('Select at least one day.')
        return ','.join(selected)


class FlexibleTaskForm(forms.ModelForm):
    # Optional day filter — empty means all days are allowed
    allowed_weekdays = forms.MultipleChoiceField(
        choices=WEEKDAY_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label='Allowed days (leave empty = all days)',
    )

    class Meta:
        model = FlexibleTask
        fields = [
            'title', 'description',
            'daily_cap_hours',
            'urgency', 'deadline', 'start_date',
            'preferred_times', 'allowed_weekdays',
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'daily_cap_hours': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'min': '0.5'}),
            'urgency': forms.Select(attrs={'class': 'form-select'}),
            'deadline': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'preferred_times': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.allowed_weekdays:
            self.initial['allowed_weekdays'] = self.instance.get_allowed_weekdays_list()

    def clean_allowed_weekdays(self):
        selected = self.cleaned_data.get('allowed_weekdays', [])
        return ','.join(selected)  # empty string = no restriction


class PomodoroSessionForm(forms.ModelForm):
    """Used by the timer page to log a completed session via a hidden form."""

    class Meta:
        model = PomodoroSession
        fields = ['task', 'date', 'start_time', 'end_time', 'session_index', 'completed']
        widgets = {
            'task': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'session_index': forms.HiddenInput(),
            'completed': forms.HiddenInput(),
        }

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['task'].queryset = FlexibleTask.objects.filter(
            user=user
        ).exclude(status='done')
        self.fields['task'].empty_label = '— No specific task —'
        self.fields['task'].required = False
