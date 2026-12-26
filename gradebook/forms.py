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
                    "max": "100",
                }
            ),
        }

    def clean_max_marks(self):
        value = self.cleaned_data.get("max_marks")
        if value is not None and (not value.is_finite() or value < Decimal("1") or value > Decimal("100")):
            raise forms.ValidationError("Max marks must be between 1 and 100.")
        return value

    def clean(self):
        cleaned = super().clean()
        cat = cleaned.get("category")
        max_marks = cleaned.get("max_marks")
        if cat == AssessmentComponent.CONTINUOUS and max_marks is not None and max_marks > Decimal("60"):
            self.add_error("max_marks", "Semester items cannot exceed 60 marks.")
        return cleaned


class CourseCtRuleForm(forms.ModelForm):
    class Meta:
        model = CourseGradingConfig
        fields = ["ct_max_marks", "ct_policy"]
        widgets = {
            "ct_max_marks": forms.NumberInput(
                attrs={
                    "class": "form-control form-control-sm mc-ct-weight-input",
                    "step": "1",
                    "min": "1",
                    "max": "50",
                    "aria-label": "CT counts as marks out of 60",
                }
            ),
            "ct_policy": forms.Select(
                attrs={
                    "class": "form-select form-select-sm mc-ct-inline-select",
                    "onchange": "this.form.submit()",
                    "aria-label": "Class Test calculation rule",
                }
            ),
        }

    def clean_ct_max_marks(self):
        val = self.cleaned_data.get("ct_max_marks")
        if val is None or not val.is_finite() or val < Decimal("1") or val > Decimal("50"):
            raise forms.ValidationError("CT weight must be between 1 and 50.")
        return val
