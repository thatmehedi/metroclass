from django.conf import settings
from django.db import models

from courses.models import Course


class CalendarEvent(models.Model):
    CLASS = "class"
    CT = "ct"
    EXAM = "exam"
    DEADLINE = "deadline"
    OTHER = "other"

    TYPE_CHOICES = [
        (CLASS, "Class / Lab"),
        (CT, "Class Test"),
        (EXAM, "Exam / Viva"),
        (DEADLINE, "Deadline"),
        (OTHER, "Other"),
    ]

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="calendar_events",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_calendar_events",
    )
    title = models.CharField(max_length=150)
    event_type = models.CharField(
        max_length=15,
        choices=TYPE_CHOICES,
        default=CLASS,
    )
    event_date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["event_date", "start_time", "id"]

    def __str__(self):
        return f"{self.title} ({self.course.title} — {self.event_date})"
