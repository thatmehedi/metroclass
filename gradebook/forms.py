from decimal import Decimal

from django import forms

from .models import AssessmentComponent, CourseGradingConfig


class AssessmentComponentForm(forms.ModelForm):
    # Teacher chooses freely inside Semester (60) or Class Test; Final Exam is fixed at 40.
    ALLOWED_CATEGORIES = [
        (AssessmentComponent.CONTINUOUS, "Semester (60)"),
        (AssessmentComponent.CT, "Class Test (CT)"),
    ]

    category = forms.ChoiceField(
        label="Section",
        choices=ALLOWED_CATEGORIES,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )

    class Meta:
        model = AssessmentComponent
        fields = ["name", "category", "max_marks"]
        labels = {
            "name": "Assessment Name",
            "category": "Section",
            "max_marks": "Max Marks",
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "placeholder": "Assessment name",
                }
            ),
            "max_marks": forms.NumberInput(
                attrs={
                    "class": "form-control form-control-sm",
                    "step": "0.5",
                    "min": "1",
                    "max": "60",
                }
            ),
        }

    def clean_max_marks(self):
        value = self.cleaned_data.get("max_marks")
        if value is not None and (value < Decimal("1") or value > Decimal("60")):
            raise forms.ValidationError("Max marks must be between 1 and 60.")
        return value


class CourseCtRuleForm(forms.ModelForm):
    class Meta:
        model = CourseGradingConfig
        fields = ["ct_policy"]
        widgets = {
            "ct_policy": forms.Select(
                attrs={
                    "class": "form-select form-select-sm mc-ct-inline-select",
                    "onchange": "this.form.submit()",
                    "aria-label": "Class Test calculation rule",
                }
            )
        }
