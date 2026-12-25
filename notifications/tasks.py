from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from courses.models import Assignment, Submission

from .emails import send_individual_emails
from .models import Notification


def send_deadline_reminders(hours_ahead=24):
    """Create in-app notifications and send emails for approaching deadlines.

    Targets active (non-archived) courses and enrolled students who have not
    submitted yet and have not already been reminded for that assignment.
    """
    now = timezone.now()
    reminder_window = now + timedelta(hours=hours_ahead)

    upcoming_assignments = Assignment.objects.filter(
        course__is_archived=False,
        due_date__gte=now,
        due_date__lte=reminder_window,
    ).select_related("course")

    notifications_to_create = []
    email_items = []

    for assignment in upcoming_assignments:
        # Skip assignments already created inside the reminder window, because
        # students received a "New assignment (due soon!)" alert on creation.
        if (
            assignment.created_at
            and assignment.created_at >= assignment.due_date - timedelta(hours=hours_ahead)
        ):
            continue

        course = assignment.course
        assignment_url = reverse("assignment_detail", args=[assignment.id])
        local_due = timezone.localtime(assignment.due_date).strftime(
            "%b %d, %Y at %I:%M %p"
        )

        submitted_ids = set(
            Submission.objects.filter(assignment=assignment).values_list(
                "student_id", flat=True
            )
        )
        notified_ids = set(
            Notification.objects.filter(
                notification_type=Notification.DEADLINE,
                link=assignment_url,
            ).values_list("recipient_id", flat=True)
        )

        enrollments = course.enrollments.select_related("student")
        for enrollment in enrollments:
            student = enrollment.student
            if student.id in submitted_ids or student.id in notified_ids:
                continue

            notifications_to_create.append(
                Notification(
                    recipient=student,
                    title=f"Reminder: {assignment.title} is due soon!",
                    message=(
                        f"Your assignment '{assignment.title}' for {course.title} "
                        f"is due on {local_due}."
                    ),
                    notification_type=Notification.DEADLINE,
                    link=assignment_url,
                )
            )
            if student.email:
                email_items.append(
                    {
                        "to": student.email,
                        "subject": f"[MetroClass Reminder] {assignment.title} is due soon",
                        "body": (
                            f"Hello {student.display_name},\n\n"
                            f"This is a reminder that '{assignment.title}' in "
                            f"{course.title} is due on {local_due}.\n\n"
                            f"Please submit your assignment before the deadline "
                            f"on MetroClass."
                        ),
                    }
                )

    if notifications_to_create:
        Notification.objects.bulk_create(notifications_to_create)
    send_individual_emails(email_items)

    return len(notifications_to_create)


# Celery periodic task wrapper (falls back to a plain function when Celery isn't installed)
try:
    from celery import shared_task

    @shared_task
    def check_deadline_reminders_task():
        return send_deadline_reminders()
except ImportError:
    def check_deadline_reminders_task():
        return send_deadline_reminders()
