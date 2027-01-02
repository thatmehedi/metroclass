from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from courses.models import Announcement, Assignment, Course, Enrollment, Submission
from notifications.models import Notification
from notifications.tasks import send_deadline_reminders

User = get_user_model()


class NotificationTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="test_teacher",
            password="Password123!",
            role=User.TEACHER,
            email="teacher@test.com",
        )
        self.student_one = User.objects.create_user(
            username="test_student_1",
            password="Password123!",
            role=User.STUDENT,
            student_id="232-115-901",
            email="student1@test.com",
        )
        self.student_two = User.objects.create_user(
            username="test_student_2",
            password="Password123!",
            role=User.STUDENT,
            student_id="232-115-902",
            email="student2@test.com",
        )
        self.course = Course.objects.create(
            teacher=self.teacher,
            title="Software Engineering",
        )
        Enrollment.objects.create(course=self.course, student=self.student_one)
        Enrollment.objects.create(course=self.course, student=self.student_two)

    def test_announcement_signal_creates_notifications_and_sends_private_emails(self):
        announcement = Announcement.objects.create(
            course=self.course,
            author=self.teacher,
            title="Class Rescheduled",
            message="Class will start at 10 AM.",
        )

        self.assertEqual(Notification.objects.count(), 2)
        n1 = Notification.objects.get(recipient=self.student_one)
        self.assertEqual(n1.notification_type, Notification.ANNOUNCEMENT)
        self.assertEqual(n1.link, reverse("course_detail", args=[self.course.id]))
        self.assertIn("Software Engineering", n1.title)

        self.assertEqual(len(mail.outbox), 2)
        recipients = {tuple(m.to) for m in mail.outbox}
        self.assertEqual(
            recipients,
            {("student1@test.com",), ("student2@test.com",)},
        )

        # Updating an existing announcement must not re-notify
        announcement.title = "Class Rescheduled (Updated)"
        announcement.save()
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_new_assignment_signal_and_later_deadline_reminder(self):
        # Created 3 days ahead -> immediate "New assignment" alert for both students
        assignment = Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Lab Project",
            instructions="Submit before deadline.",
            due_date=timezone.now() + timedelta(days=3),
        )
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.ASSIGNMENT
            ).count(),
            2,
        )
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("New assignment", mail.outbox[0].subject)

        # Editing an existing assignment must not re-notify
        assignment.title = "Lab Project v2"
        assignment.save()
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 2)

        # student_two submits; simulate time passing until deadline is 12 hours away
        Submission.objects.create(
            assignment=assignment,
            student=self.student_two,
            file="submissions/lab.pdf",
        )
        Assignment.objects.filter(id=assignment.id).update(
            created_at=timezone.now() - timedelta(days=2),
            due_date=timezone.now() + timedelta(hours=12),
        )

        # Reminder notifies only student_one (student_two already submitted)
        count = send_deadline_reminders()
        self.assertEqual(count, 1)
        self.assertEqual(
            Notification.objects.filter(
                notification_type=Notification.DEADLINE,
                recipient=self.student_one,
            ).count(),
            1,
        )
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(mail.outbox[2].to, ["student1@test.com"])

        # Second run does not send duplicate reminders
        self.assertEqual(send_deadline_reminders(), 0)
        self.assertEqual(len(mail.outbox), 3)

    def test_due_soon_new_assignment_notifies_once_and_skips_duplicate_reminder(self):
        # Created due in 6 hours -> immediate "New assignment (due soon!)" alert
        Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Same Day Quiz",
            instructions="Submit today.",
            due_date=timezone.now() + timedelta(hours=6),
        )
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 2)
        n1 = Notification.objects.get(recipient=self.student_one)
        self.assertEqual(n1.notification_type, Notification.ASSIGNMENT)
        self.assertIn("due soon", n1.title)

        # check_deadlines skips it so students aren't emailed twice
        self.assertEqual(send_deadline_reminders(), 0)
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(len(mail.outbox), 2)

    def test_archived_course_and_far_future_assignment_skip_reminders(self):
        Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Next Week Homework",
            instructions="Due later.",
            due_date=timezone.now() + timedelta(days=5),
        )
        archived_course = Course.objects.create(
            teacher=self.teacher,
            title="Old Course",
            is_archived=True,
        )
        Enrollment.objects.create(course=archived_course, student=self.student_one)
        Assignment.objects.create(
            course=archived_course,
            created_by=self.teacher,
            title="Archived Assignment",
            instructions="Should skip.",
            due_date=timezone.now() + timedelta(hours=6),
        )

        # Only the 2 active-course students got the "New assignment" alert; 0 reminders
        self.assertEqual(Notification.objects.count(), 2)
        self.assertEqual(send_deadline_reminders(), 0)
        self.assertEqual(Notification.objects.count(), 2)

    def test_notification_views_badge_and_mark_read(self):
        Announcement.objects.create(
            course=self.course,
            author=self.teacher,
            title="Quiz Notice",
            message="Quiz tomorrow.",
        )
        notification = Notification.objects.get(recipient=self.student_one)

        self.client.force_login(self.student_one)
        response = self.client.get(reverse("notification_list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["unread_notifications_count"], 1)
        self.assertContains(response, "Quiz Notice")

        read_resp = self.client.get(
            reverse("mark_notification_as_read", args=[notification.id])
        )
        self.assertRedirects(read_resp, reverse("course_detail", args=[self.course.id]))
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

        # Mark all as read requires POST
        self.assertEqual(
            self.client.get(reverse("mark_all_notifications_as_read")).status_code,
            405,
        )
        Announcement.objects.create(
            course=self.course,
            author=self.teacher,
            title="Lab Notice",
            message="Bring laptop.",
        )
        post_resp = self.client.post(reverse("mark_all_notifications_as_read"))
        self.assertRedirects(post_resp, reverse("notification_list"))
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.student_one, is_read=False
            ).count(),
            0,
        )

    def test_resend_api_used_when_key_is_set(self):
        import json
        from unittest.mock import MagicMock, patch
        from django.test import override_settings
        from notifications.emails import send_individual_emails

        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False

        with override_settings(
            RESEND_API_KEY="re_test_key_123",
            RESEND_FROM_EMAIL="MetroClass <onboarding@resend.dev>",
        ), patch("notifications.emails.urlopen", return_value=mock_resp) as mock_open:
            sent = send_individual_emails(
                [{"to": "me@example.com", "subject": "Hello", "body": "Test body"}]
            )
            self.assertEqual(sent, 1)
            req = mock_open.call_args[0][0]
            self.assertEqual(req.full_url, "https://api.resend.com/emails")
            self.assertEqual(req.get_header("Authorization"), "Bearer re_test_key_123")
            payload = json.loads(req.data.decode("utf-8"))
            self.assertEqual(payload["to"], ["me@example.com"])
            self.assertEqual(payload["from"], "MetroClass <onboarding@resend.dev>")
