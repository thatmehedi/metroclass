from django.conf import settings
from django.db import models


class Notification(models.Model):
    ANNOUNCEMENT = "announcement"
    ASSIGNMENT = "assignment"
    DEADLINE = "deadline"
    GENERAL = "general"

    TYPE_CHOICES = [
        (ANNOUNCEMENT, "New Announcement"),
        (ASSIGNMENT, "New Assignment"),
        (DEADLINE, "Approaching Deadline"),
        (GENERAL, "General"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    notification_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default=GENERAL,
    )
    link = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "is_read"]),
            models.Index(fields=["recipient", "notification_type", "link"]),
        ]

    def __str__(self):
        return f"{self.recipient.username} - {self.title}"
