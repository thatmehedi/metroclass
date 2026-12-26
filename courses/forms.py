from datetime import timedelta
from decimal import Decimal
import os

from django import forms
from django.utils import timezone

from .models import Announcement, Assignment, Course, CourseGroup, StudyMaterial, Submission

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
BLOCKED_UPLOAD_EXTENSIONS = {
    ".html", ".htm", ".xhtml", ".svg", ".xml",
    ".js", ".mjs", ".php", ".py", ".sh",
    ".bat", ".cmd", ".exe", ".msi", ".vbs", ".ps1", ".jar",
}


def _validate_uploaded_file(uploaded_file):
    if not uploaded_file:
        return uploaded_file
    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext in BLOCKED_UPLOAD_EXTENSIONS:
        raise forms.ValidationError(
            f"'{ext}' files are blocked for security. Upload a PDF, document, slide, image, or zip instead."
        )
    if uploaded_file.size and uploaded_file.size > MAX_UPLOAD_BYTES:
        raise forms.ValidationError("File size must be 15 MB or smaller.")
    return uploaded_file


class CourseForm(forms.ModelForm):
    new_group_name = forms.CharField(
        required=False,
        label="Or create a new group (optional)",
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Example: Batch 62"}
        ),
    )

    class Meta:
        model = Course
        fields = [
            "title",
            "subject_code",
            "credits",
            "semester",
            "group",
            "description",
            "accent_color",
        ]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Course title",
                }
            ),
            "subject_code": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "e.g. CSE-211",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "placeholder": "Brief course description",
                    "rows": 3,
                }
            ),
            "credits": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.5", "min": "0.5", "max": "10"}
            ),
            "semester": forms.Select(attrs={"class": "form-select"}),
            "accent_color": forms.TextInput(
                attrs={"class": "form-control form-control-color", "type": "color"}
            ),
        }

    field_order = [
        "title",
        "subject_code",
        "credits",
        "semester",
        "group",
        "new_group_name",
        "description",
        "accent_color",
    ]

    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject_code"].required = True
        self.fields["subject_code"].label = "Subject code"
        self.fields["semester"].required = False
        self.fields["semester"].choices = [("", "Select semester")] + list(
            Course.SEMESTER_CHOICES
        )
        self.fields["group"].required = False
        self.fields["group"].label = "Group (Batch)"
        self.fields["group"].empty_label = "No Group"
        self.fields["group"].queryset = CourseGroup.objects.filter(teacher=teacher) if teacher else CourseGroup.objects.none()
        self.fields["group"].widget.attrs["class"] = "form-select"
        self.fields["accent_color"].label = "Course accent color"
        self.fields["accent_color"].help_text = "Used as the banner tint for the course card and header."

    def clean_subject_code(self):
        code = (self.cleaned_data.get("subject_code") or "").strip().upper()
        if not code:
            raise forms.ValidationError("Subject code is required (e.g. CSE-101).")
        return code

    def clean_credits(self):
        credits = self.cleaned_data.get("credits")
        if credits is not None and (credits < Decimal("0.5") or credits > Decimal("10.0")):
            raise forms.ValidationError("Credits must be between 0.5 and 10.0.")
        return credits


class CourseEditForm(forms.ModelForm):
    class Meta:
        model = Course
        fields = [
            "title",
            "subject_code",
            "credits",
            "semester",
            "group",
            "description",
            "accent_color",
        ]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Course title"}),
            "subject_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g. CSE-211"}),
            "description": forms.Textarea(attrs={"class": "form-control", "placeholder": "Brief course description", "rows": 3}),
            "credits": forms.NumberInput(attrs={"class": "form-control", "step": "0.5", "min": "0.5", "max": "10"}),
            "semester": forms.Select(attrs={"class": "form-select"}),
            "accent_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
        }

    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject_code"].required = True
        self.fields["subject_code"].label = "Subject code"
        self.fields["semester"].required = False
        self.fields["semester"].choices = [("", "Select semester")] + list(
            Course.SEMESTER_CHOICES
        )
        self.fields["group"].required = False
        self.fields["group"].label = "Group (Batch)"
        self.fields["group"].empty_label = "No Group"
        self.fields["group"].queryset = CourseGroup.objects.filter(teacher=teacher) if teacher else CourseGroup.objects.none()
        self.fields["group"].widget.attrs["class"] = "form-select"
        self.fields["accent_color"].label = "Course accent color"
        self.fields["accent_color"].help_text = "Used as the banner tint for the course card and header."

    def clean_subject_code(self):
        code = (self.cleaned_data.get("subject_code") or "").strip().upper()
        if not code:
            raise forms.ValidationError("Subject code is required (e.g. CSE-101).")
        return code

    def clean_credits(self):
        credits = self.cleaned_data.get("credits")
        if credits is not None and (credits < Decimal("0.5") or credits > Decimal("10.0")):
            raise forms.ValidationError("Credits must be between 0.5 and 10.0.")
        return credits

class CourseGroupForm(forms.ModelForm):
    class Meta:
        model = CourseGroup
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Example: Batch 62"}
            )
        }


class JoinCourseForm(forms.Form):
    course_code = forms.CharField(
        max_length=6,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Enter 6-character course code",
            }
        ),
    )
    retake_semester = forms.ChoiceField(
        required=False,
        label="Retake semester (optional)",
        choices=[("", "Use course's default semester")] + list(Course.SEMESTER_CHOICES),
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def clean_course_code(self):
        return self.cleaned_data["course_code"].strip().upper()


class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ["title", "message"]
        widgets = {
            "title": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Announcement title",
                }
            ),
            "message": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "placeholder": "Write your announcement",
                    "rows": 5,
                }
            ),
        }


class QuickAnnouncementForm(forms.Form):
    course = forms.ModelChoiceField(
        queryset=Course.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    title = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Announcement title"}
        ),
    )
    message = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "placeholder": "Write your course update",
                "rows": 5,
            }
        ),
    )

    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].queryset = Course.objects.filter(
            teacher=teacher, is_archived=False
        ).order_by("-created_at") if teacher else Course.objects.none()


class AssignmentForm(forms.ModelForm):
    class Meta:
        model = Assignment
        fields = ["title", "max_marks", "instructions", "resource_file", "resource_link", "due_date"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Assignment title"}
            ),
            "max_marks": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "min": "1",
                    "max": "60",
                    "step": "0.5",
                    "placeholder": "e.g. 10, 15, or 20",
                }
            ),
            "instructions": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "placeholder": "Explain what students need to do",
                    "rows": 6,
                }
            ),
            "resource_file": forms.ClearableFileInput(
                attrs={"class": "form-control"}
            ),
            "resource_link": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Google Drive, Docs, YouTube, or website link (optional)",
                }
            ),
            "due_date": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["max_marks"].label = "Total marks"
        self.fields["max_marks"].help_text = "Auto-links to the Marks tab (e.g. Assignment 1, Assignment 2)."
        self.fields["resource_file"].label = "Attachment (optional)"
        self.fields["resource_file"].help_text = "Add any supporting file for students to download."
        self.fields["resource_link"].label = "Resource link (optional)"
        self.fields["resource_link"].help_text = "Add a website, Google Drive, Docs, or YouTube link."
        self.fields["due_date"].input_formats = ["%Y-%m-%dT%H:%M"]
        minimum_due_date = timezone.localtime(timezone.now() + timedelta(minutes=1))
        self.fields["due_date"].widget.attrs["min"] = minimum_due_date.strftime(
            "%Y-%m-%dT%H:%M"
        )

    def clean_resource_file(self):
        return _validate_uploaded_file(self.cleaned_data.get("resource_file"))

    def clean_due_date(self):
        due_date = self.cleaned_data["due_date"]

        if due_date <= timezone.now():
            raise forms.ValidationError("Due date must be in the future.")

        return due_date


class QuickAssignmentForm(forms.Form):
    course = forms.ModelChoiceField(
        queryset=Course.objects.none(),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    title = forms.CharField(
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Assignment title"}
        ),
    )
    max_marks = forms.DecimalField(
        initial=Decimal("10.00"),
        min_value=Decimal("1.00"),
        max_value=Decimal("60.00"),
        decimal_places=2,
        label="Total marks",
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": "1",
                "max": "60",
                "step": "0.5",
                "placeholder": "e.g. 10, 15, or 20",
            }
        ),
    )
    instructions = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "placeholder": "Optional short instructions",
                "rows": 3,
            }
        ),
    )
    due_date = forms.DateTimeField(
        label="Due date",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"class": "form-control", "type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
    )

    def __init__(self, *args, teacher=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["course"].queryset = Course.objects.filter(
            teacher=teacher, is_archived=False
        ).order_by("-created_at") if teacher else Course.objects.none()
        minimum_due_date = timezone.localtime(timezone.now() + timedelta(minutes=1))
        self.fields["due_date"].widget.attrs["min"] = minimum_due_date.strftime(
            "%Y-%m-%dT%H:%M"
        )

    def clean_resource_file(self):
        return _validate_uploaded_file(self.cleaned_data.get("resource_file"))

    def clean_due_date(self):
        due_date = self.cleaned_data["due_date"]
        if due_date <= timezone.now():
            raise forms.ValidationError("Due date must be in the future.")
        return due_date


class SubmissionForm(forms.ModelForm):
    class Meta:
        model = Submission
        fields = ["file", "comment"]
        widgets = {
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "comment": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "placeholder": "Optional note for your teacher",
                    "rows": 4,
                }
            ),
        }

    def clean_file(self):
        return _validate_uploaded_file(self.cleaned_data.get("file"))


class GradeSubmissionForm(forms.ModelForm):
    class Meta:
        model = Submission
        fields = ["score", "feedback"]
        widgets = {
            "score": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Example: 85",
                    "min": "0",
                    "step": "0.01",
                }
            ),
            "feedback": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "placeholder": "Write helpful feedback for this student",
                    "rows": 5,
                }
            ),
        }

    def __init__(self, *args, max_marks=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_marks = max_marks
        self.fields["score"].required = True
        if max_marks is not None:
            mx = f"{Decimal(max_marks).normalize():f}"
            self.fields["score"].label = f"Marks (out of {mx})"
            self.fields["score"].widget.attrs["max"] = str(max_marks)
            self.fields["score"].widget.attrs["placeholder"] = f"0 – {mx}"
        else:
            self.fields["score"].label = "Marks"
        self.fields["feedback"].required = True
        self.fields["feedback"].label = "Written feedback"

    def clean_score(self):
        score = self.cleaned_data.get("score")
        if score is not None and self.max_marks is not None and score > self.max_marks:
            raise forms.ValidationError(f"Marks cannot exceed {self.max_marks}.")
        return score


class StudyMaterialForm(forms.ModelForm):
    class Meta:
        model = StudyMaterial
        fields = ["title", "file", "external_link"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "Lecture title"}
            ),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
            "external_link": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Google Drive, Google Docs, YouTube, or website link",
                }
            ),
        }

    def clean_file(self):
        return _validate_uploaded_file(self.cleaned_data.get("file"))

    def clean(self):
        cleaned_data = super().clean()
        file = cleaned_data.get("file")
        external_link = cleaned_data.get("external_link")

        if not file and not external_link:
            raise forms.ValidationError("Upload one file or add one link.")

        return cleaned_data
