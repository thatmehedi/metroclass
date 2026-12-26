from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from courses.models import Course


class Quiz(models.Model):
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="quizzes",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_quizzes",
    )
    title = models.CharField(max_length=150)
    instructions = models.TextField(blank=True, default="")
    duration_minutes = models.PositiveSmallIntegerField(
        default=15,
        validators=[MinValueValidator(1)],
    )
    start_time = models.DateTimeField(null=True, blank=True)
    due_date = models.DateTimeField()
    is_published = models.BooleanField(default=True)
    grade_component = models.OneToOneField(
        "gradebook.AssessmentComponent",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="linked_quiz",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.course.title})"

    @property
    def total_marks(self):
        return sum((q.marks for q in self.questions.all()), Decimal("0.00"))

    @property
    def end_time(self):
        if self.start_time:
            return self.start_time + timedelta(minutes=int(self.duration_minutes or 15))
        return self.due_date

    @property
    def status(self):
        now = timezone.now()
        if self.start_time and now < self.start_time:
            return "upcoming"
        if now > self.end_time:
            return "ended"
        return "live"

    @property
    def seconds_until_start(self):
        if not self.start_time:
            return 0
        return max(0, int((self.start_time - timezone.now()).total_seconds()))

    @property
    def seconds_remaining(self):
        return max(0, int((self.end_time - timezone.now()).total_seconds()))


class QuizQuestion(models.Model):
    MCQ = "mcq"
    WRITTEN = "written"
    TYPE_CHOICES = [
        (MCQ, "MCQ"),
        (WRITTEN, "Written Answer"),
    ]
    OPTION_CHOICES = [
        ("A", "A"),
        ("B", "B"),
        ("C", "C"),
        ("D", "D"),
    ]

    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="questions",
    )
    question_type = models.CharField(
        max_length=10,
        choices=TYPE_CHOICES,
        default=MCQ,
    )
    text = models.TextField()
    marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal("1.00"),
        validators=[MinValueValidator(Decimal("0.50"))],
    )
    option_a = models.CharField(max_length=255, blank=True, default="")
    option_b = models.CharField(max_length=255, blank=True, default="")
    option_c = models.CharField(max_length=255, blank=True, default="")
    option_d = models.CharField(max_length=255, blank=True, default="")
    options_json = models.JSONField(default=list, blank=True)
    correct_option = models.CharField(
        max_length=2,
        blank=True,
        default="",
    )
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"Q{self.order}: {self.text[:50]}"

    def options_list(self):
        if self.options_json:
            return [
                (chr(65 + idx), text)
                for idx, text in enumerate(self.options_json)
                if str(text).strip()
            ]
        legacy = [
            ("A", self.option_a),
            ("B", self.option_b),
            ("C", self.option_c),
            ("D", self.option_d),
        ]
        return [(key, text) for key, text in legacy if (text or "").strip()]


class QuizSubmission(models.Model):
    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="submissions",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_submissions",
        limit_choices_to={"role": "student"},
    )
    mcq_score = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    mcq_max = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    written_score = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    written_max = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    total_score = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0.00"))
    is_graded = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["quiz", "student"],
                name="unique_quiz_student_submission",
            )
        ]
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"{self.student.display_name} — {self.quiz.title} ({self.total_score})"


class QuizAnswer(models.Model):
    submission = models.ForeignKey(
        QuizSubmission,
        on_delete=models.CASCADE,
        related_name="answers",
    )
    question = models.ForeignKey(
        QuizQuestion,
        on_delete=models.CASCADE,
        related_name="answers",
    )
    selected_option = models.CharField(max_length=1, blank=True, default="")
    written_text = models.TextField(blank=True, default="")
    marks_awarded = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["submission", "question"],
                name="unique_submission_question_answer",
            )
        ]
