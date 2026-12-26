from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from courses.models import Course


class CourseGradingConfig(models.Model):
    BEST_1 = "best_1"
    BEST_2_AVG = "best_2_avg"
    ALL_AVG = "all_avg"
    SUM = "sum"

    CT_POLICY_CHOICES = [
        (BEST_1, "Best 1 CT"),
        (BEST_2_AVG, "Best 2 CTs Average"),
        (ALL_AVG, "Average of All CTs"),
        (SUM, "Total / Sum (scaled)"),
    ]

    course = models.OneToOneField(
        Course,
        on_delete=models.CASCADE,
        related_name="grading_config",
    )
    ct_policy = models.CharField(
        max_length=20,
        choices=CT_POLICY_CHOICES,
        default=BEST_2_AVG,
    )
    ct_max_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("20.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Grading config — {self.course.title}"


class AssessmentComponent(models.Model):
    CONTINUOUS = "continuous"
    CT = "ct"
    FINAL = "final"

    CATEGORY_CHOICES = [
        (CONTINUOUS, "Semester (60)"),
        (CT, "Class Test"),
        (FINAL, "Final Exam (40)"),
    ]

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="assessment_components",
    )
    name = models.CharField(max_length=80)
    category = models.CharField(
        max_length=15,
        choices=CATEGORY_CHOICES,
        default=CONTINUOUS,
    )
    max_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[MinValueValidator(Decimal("0.50"))],
    )
    is_published = models.BooleanField(default=False)
    include_in_ct = models.BooleanField(default=True)
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["course", "name"],
                name="unique_course_assessment_name",
            )
        ]

    def __str__(self):
        return f"{self.course.title} — {self.name} ({self.max_marks})"


class ComponentMark(models.Model):
    component = models.ForeignKey(
        AssessmentComponent,
        on_delete=models.CASCADE,
        related_name="marks",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="component_marks",
        limit_choices_to={"role": "student"},
    )
    score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["component", "student"],
                name="unique_component_student_mark",
            )
        ]

    def __str__(self):
        return f"{self.student.display_name} — {self.component.name}: {self.score}"


class AssessmentGroupRule(models.Model):
    """Unified 'Counts As' + rule for any assessment type with 2+ columns."""

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="group_rules",
    )
    group_key = models.CharField(max_length=30)
    max_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("10.00"),
        validators=[MinValueValidator(Decimal("0.50"))],
    )
    policy = models.CharField(
        max_length=20,
        choices=CourseGradingConfig.CT_POLICY_CHOICES,
        default=CourseGradingConfig.ALL_AVG,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["course", "group_key"],
                name="unique_course_group_rule",
            )
        ]

    def __str__(self):
        return f"{self.course.title} — {self.group_key}: {self.max_marks} ({self.policy})"
