from datetime import timedelta

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone

from courses.models import Announcement, Assignment

from .emails import send_individual_emails
from .models import Notification


@receiver(post_save, sender=Announcement)
def notify_students_on_announcement(sender, instance, created, **kwargs):
    if not created:
        return

    course = instance.course
    if course.is_archived:
        return

    enrollments = list(course.enrollments.select_related("student"))
    if not enrollments:
        return

    course_url = reverse("course_detail", args=[course.id])
    notifications_to_create = []
    email_items = []

    for enrollment in enrollments:
        student = enrollment.student
        notifications_to_create.append(
            Notification(
                recipient=student,
                title=f"New announcement in {course.title}",
                message=f"{instance.title}: {instance.message}",
                notification_type=Notification.ANNOUNCEMENT,
                link=course_url,
            )
        )
        if student.email:
            email_items.append(
                {
                    "to": student.email,
                    "subject": f"[MetroClass] New announcement in {course.title}",
                    "body": (
                        f"Hello {student.display_name},\n\n"
                        f"A new announcement was posted in {course.title} "
                        f"by {instance.author.display_name}:\n\n"
                        f"Title: {instance.title}\n\n"
                        f"{instance.message}\n\n"
                        f"Sign in to MetroClass to view the course."
                    ),
                }
            )

    Notification.objects.bulk_create(notifications_to_create)
    send_individual_emails(email_items)


@receiver(post_save, sender=Assignment)
def notify_students_on_assignment(sender, instance, created, **kwargs):
    """Notify enrolled students immediately whenever a teacher creates an assignment."""
    if not created:
        return

    course = instance.course
    if course.is_archived or not instance.due_date:
        return

    enrollments = list(course.enrollments.select_related("student"))
    if not enrollments:
        return

    now = timezone.now()
    is_due_soon = now <= instance.due_date <= now + timedelta(hours=24)
    assignment_url = reverse("assignment_detail", args=[instance.id])
    local_due = timezone.localtime(instance.due_date).strftime(
        "%b %d, %Y at %I:%M %p"
    )

    if is_due_soon:
        title = f"New assignment in {course.title} (due soon!)"
        subject = f"[MetroClass] New assignment (due soon): {instance.title}"
        due_note = f"Due soon: {local_due}."
    else:
        title = f"New assignment in {course.title}"
        subject = f"[MetroClass] New assignment in {course.title}: {instance.title}"
        due_note = f"Due date: {local_due}."

    notifications_to_create = []
    email_items = []

    for enrollment in enrollments:
        student = enrollment.student
        notifications_to_create.append(
            Notification(
                recipient=student,
                title=title,
                message=(
                    f"Your teacher posted a new assignment: '{instance.title}'. "
                    f"{due_note}"
                ),
                notification_type=Notification.ASSIGNMENT,
                link=assignment_url,
            )
        )
        if student.email:
            email_items.append(
                {
                    "to": student.email,
                    "subject": subject,
                    "body": (
                        f"Hello {student.display_name},\n\n"
                        f"Your teacher {instance.created_by.display_name} posted a "
                        f"new assignment in {course.title}:\n\n"
                        f"Assignment: {instance.title}\n"
                        f"{due_note}\n\n"
                        f"Instructions:\n{instance.instructions}\n\n"
                        f"Sign in to MetroClass to view and submit your work."
                    ),
                }
            )

    Notification.objects.bulk_create(notifications_to_create)
    send_individual_emails(email_items)
