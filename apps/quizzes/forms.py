from datetime import timedelta
from decimal import Decimal
from config.utils import clean_file_size
from config.validators import image_validator
from django import forms
from django.core.exceptions import ValidationError
from apps.quizzes.models import Option, Question, Quiz, Section

class QuizForm(forms.ModelForm):
    title = forms.CharField(max_length=100,
        widget=forms.TextInput(attrs={'placeholder':'Title', 
        'class':'form-input w-full', 'autofocus': True }),
    )
    time_limit = forms.DurationField(
        required=False,
        widget=forms.TextInput(attrs={
        'class':'form-input w-full','placeholder':'Section-wise configured (e.g. 01:00:00)'
    }))
    switch_sections = forms.BooleanField(initial=False,
        required=False,
        widget=forms.CheckboxInput(attrs={
        'class':'scheme-dark',
    }))
    marks_per_question = forms.DecimalField(
        required=False,
        step_size=0.25,
        min_value=Decimal(1.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full','placeholder':'Section-wise configured (e.g. 4.00)'
    }))
    negative_marks_per_question=forms.DecimalField(
        required=False,
        step_size=0.25,
        min_value=Decimal(0.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full','placeholder':'Section-wise configured (e.g. 1.00)'
    }))

    class Meta:
        model = Quiz
        fields = ['title','time_limit','switch_sections','marks_per_question','negative_marks_per_question']

    def clean_time_limit(self):
        duration = self.cleaned_data.get('time_limit')

        if duration is not None:
            if duration <= timedelta(0):
                raise ValidationError('Time limit must be greater than zero.')

            if duration > timedelta(hours=6):
                raise ValidationError('Time limit cannot exceed 6 hours.')

        return duration

    def clean(self):
        cleaned_data = super().clean()
        marks_per_question = cleaned_data.get('marks_per_question')
        negative_marks_per_question = cleaned_data.get('negative_marks_per_question')

        if marks_per_question is not None and negative_marks_per_question is not None and marks_per_question < negative_marks_per_question:
            raise ValidationError('Negative marks must be less than or equal to the marks awarded for a correct answer.')

class QuizTitleForm(forms.ModelForm):
    title = forms.CharField(max_length=100,
        required=False,
        widget=forms.TextInput(attrs={'placeholder':'search by title', 
        'class':'form-input w-full', 'autofocus': True }),
    )
    class Meta:
        model = Quiz
        fields = ['title']

class SectionTitleForm(forms.ModelForm):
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

class EditSectionForm(forms.ModelForm):
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                'autofocus': True,
                'class': 'form-input w-full',
            }
        )
    )
    
    time_limit = forms.DurationField(
        required=False,
        label="Time Limit for this section.",
        widget=forms.TextInput(
            attrs={
                'class':'form-input w-full',
                'placeholder':'Quiz-wide configured (e.g. 01:00:00)'
                }
            )
        )

    marks_per_question = forms.DecimalField(
        required=False,
        label="Marks per question for this section.",
        step_size=0.25,
        min_value=Decimal(1.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full','placeholder':'Quiz-wide configured (e.g. 4.00)'
    }))

    negative_marks_per_question=forms.DecimalField(
        required=False,
        label="Negative marks per question for this section.",
        step_size=0.25,
        min_value=Decimal(0.00),
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            'class':'form-input w-full','placeholder':'Quiz-wide configured (e.g. 1.00)'
    }))

    def clean_time_limit(self):
        duration = self.cleaned_data.get('time_limit')

        if duration is not None:
            if duration <= timedelta(0):
                raise ValidationError('Time limit must be greater than zero.')

            if duration > timedelta(hours=2):
                raise ValidationError('Time limit cannot exceed 2 hours for each section.')

        return duration
    
    def clean(self):
        cleaned_data = super().clean()
        marks_per_question = cleaned_data.get('marks_per_question')
        negative_marks_per_question = cleaned_data.get('negative_marks_per_question')

        if marks_per_question is not None and negative_marks_per_question is not None and marks_per_question < negative_marks_per_question:
            raise ValidationError('Negative marks must be less than or equal to the marks awarded for a correct answer.')
    
    class Meta:
        model = Section
        fields = ['description','time_limit','marks_per_question','negative_marks_per_question']

class QuestionForm(forms.ModelForm):
    text = forms.CharField(
        widget=forms.Textarea(
            attrs={
                'autofocus': True,
                'class': 'form-input w-full',
                'rows': 5,
            }
        )
    )
    image = forms.ImageField(widget=forms.FileInput(
        attrs={'class': "file-input"}),
        required=False,
        validators=[image_validator],
        label="Image size cannot exceed 10kb"
    )

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image:
            clean_file_size(image,max_size=0.01)
        return image

    class Meta:
        model = Question
        fields = ['text','image']


class OptionForm(forms.ModelForm):
    text = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={ 'placeholder':'Option Text',
        'class':'form-input w-full', 'autofocus': True }),
    )
    is_correct = forms.BooleanField(
        initial=False,
        label="Correct",
        required=False,
        widget=forms.CheckboxInput(attrs={
        'class':'scheme-dark',
    }))
    class Meta:
        model = Option
        fields = ['text','is_correct']