from datetime import timedelta
from decimal import Decimal

from django import forms
from apps.quizzes.models import Quiz, Section

class QuizForm(forms.ModelForm):
    title = forms.CharField(max_length=100,
        widget=forms.TextInput(attrs={'placeholder':'Title', 
        'class':'form-input w-full', 'autofocus': True }),
    )
    time_limit = forms.DurationField(initial='01:00:00',
        widget=forms.TextInput(attrs={
        'class':'form-input w-full',
    }))
    switch_sections = forms.BooleanField(initial=False,
        widget=forms.CheckboxInput(attrs={
        'class':'scheme-dark',
    }))
    marks_per_question = forms.DecimalField(initial=Decimal("1.00"),
        step_size=0.25,
        min_value=Decimal(1.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full',
    }))
    negative_marks_per_question=forms.DecimalField(initial=Decimal("0.00"),
        step_size=0.25,
        min_value=Decimal(0.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full',
    }))

    class Meta:
        model = Quiz
        fields = ['title','time_limit','switch_sections','marks_per_question','negative_marks_per_question']

    def clean_time_limit(self):
        duration = self.cleaned_data.get('time_limit')

        if duration:
            if duration <= timedelta(0):
                self.add_error('time_limit','Time limit must be greater than zero.')

            if duration > timedelta(hours=6):
                self.add_error('time_limit','Time limit cannot exceed 6 hours.')

        return duration

    def clean(self):
        cleaned_data = super().clean()
        marks_per_question = cleaned_data.get('marks_per_question')
        negative_marks_per_question = cleaned_data.get('marks_per_question')

        if marks_per_question < negative_marks_per_question:
            self.add_error('negative_marks_per_question','Negative marks must be less than or equal to the marks awarded for a correct answer.')

class SearchQuizForm(forms.ModelForm):
    title = forms.CharField(max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder':'search by title', 
        'class':'form-input w-full', 'autofocus': True }),
    )
    class Meta:
        model = Quiz
        fields = ['title']

class SectionForm(forms.ModelForm):
    title = forms.CharField(max_length=100,
        widget=forms.TextInput(attrs={'placeholder':'Title', 
        'class':'form-input w-full', 'autofocus': True }),
    )
    class Meta:
        model = Section
        fields = ['title']

DIRECTION_CHOICES = (
    ('L','Left'),
    ('R','Right')
)

class MoveSectionForm(forms.Form):
    direction = forms.ChoiceField(
        choices=DIRECTION_CHOICES,
        widget=forms.RadioSelect(attrs={
            'class':'scheme-dark',
        }),
    )

class EditSectionDescriptionForm(forms.ModelForm):
    description = forms.CharField(
        widget=forms.Textarea(
            attrs={
                'autofocus': True,
                'class': 'form-input w-full',
                'rows': 5,
            }
        )
    )
    class Meta:
        model = Section
        fields = ['description']