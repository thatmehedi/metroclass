from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from courses.models import Assignment, Course, Enrollment
from quiz.models import Quiz

from .models import CalendarEvent

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ClassCalendarTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="cal_teacher",
            email="cal_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.other_teacher = User.objects.create_user(
            username="cal_other_teacher",
            email="cal_other_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.student = User.objects.create_user(
            username="cal_student",
            email="cal_student@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-301",
        )
        self.course = Course.objects.create(
            title="Operating Systems",
            subject_code="CSE-305",
            semester="3.1",
            credits=Decimal("3.0"),
            teacher=self.teacher,
        )
        Enrollment.objects.create(course=self.course, student=self.student)

    def test_calendar_shows_assignments_published_quizzes_and_events(self):
        today = timezone.localdate()
        Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Scheduler Lab",
            instructions="Implement RR.",
            max_marks=Decimal("10.00"),
            due_date=timezone.now() + timedelta(days=1),
        )
        Quiz.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Live OS Quiz",
            duration_minutes=20,
            start_time=timezone.now() + timedelta(days=1),
            due_date=timezone.now() + timedelta(days=1, minutes=20),
            is_published=True,
        )
        Quiz.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Secret Draft Quiz",
            duration_minutes=15,
            start_time=timezone.now() + timedelta(days=1),
            due_date=timezone.now() + timedelta(days=1, minutes=15),
            is_published=False,
        )

        # Teacher creates custom event
        self.client.force_login(self.teacher)
        resp = self.client.post(
            reverse("calendar_create_event"),
            {
                "course_id": str(self.course.id),
                "title": "Midterm Viva",
                "event_type": CalendarEvent.EXAM,
                "event_date": today.isoformat(),
                "start_time": "10:30",
                "notes": "Room 402",
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(CalendarEvent.objects.filter(course=self.course, title="Midterm Viva").exists())

        # Teacher sees all 4 items
        t_cal = self.client.get(f"{reverse('calendar_month')}?year={today.year}&month={today.month}")
        self.assertContains(t_cal, "Scheduler Lab")
        self.assertContains(t_cal, "Live OS Quiz")
        self.assertContains(t_cal, "Secret Draft Quiz")
        self.assertContains(t_cal, "Midterm Viva")

        # Student sees assignment, published quiz, event — NOT draft quiz
        self.client.force_login(self.student)
        s_cal = self.client.get(f"{reverse('calendar_month')}?year={today.year}&month={today.month}")
        self.assertContains(s_cal, "Scheduler Lab")
        self.assertContains(s_cal, "Live OS Quiz")
        self.assertContains(s_cal, "Midterm Viva")
        self.assertNotContains(s_cal, "Secret Draft Quiz")

    def test_permissions_archived_guard_and_month_rollover(self):
        ev = CalendarEvent.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Extra Class",
            event_type=CalendarEvent.CLASS,
            event_date=date(2026, 12, 28),
        )

        # Student cannot create or delete events
        self.client.force_login(self.student)
        self.client.post(
            reverse("calendar_create_event"),
            {"course_id": str(self.course.id), "title": "Hack", "event_date": "2026-12-29"},
        )
        self.assertFalse(CalendarEvent.objects.filter(title="Hack").exists())
        self.client.post(reverse("calendar_delete_event", args=[ev.id]))
        self.assertTrue(CalendarEvent.objects.filter(id=ev.id).exists())

        # Other teacher cannot create or delete events
        self.client.force_login(self.other_teacher)
        self.client.post(
            reverse("calendar_create_event"),
            {"course_id": str(self.course.id), "title": "Other", "event_date": "2026-12-29"},
        )
        self.assertFalse(CalendarEvent.objects.filter(title="Other").exists())
        self.client.post(reverse("calendar_delete_event", args=[ev.id]))
        self.assertTrue(CalendarEvent.objects.filter(id=ev.id).exists())

        # Dec 2026 rolls forward to Jan 2027, Jan 2027 rolls back to Dec 2026
        dec_page = self.client.get(f"{reverse('calendar_month')}?year=2026&month=12")
        self.assertEqual(dec_page.context["next_year"], 2027)
        self.assertEqual(dec_page.context["next_month"], 1)
        jan_page = self.client.get(f"{reverse('calendar_month')}?year=2027&month=1")
        self.assertEqual(jan_page.context["prev_year"], 2026)
        self.assertEqual(jan_page.context["prev_month"], 12)

        # Archived course blocks creating & deleting events
        self.course.is_archived = True
        self.course.save(update_fields=["is_archived"])
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("calendar_create_event"),
            {"course_id": str(self.course.id), "title": "Archived Event", "event_date": "2026-12-29"},
        )
        self.assertFalse(CalendarEvent.objects.filter(title="Archived Event").exists())
        self.client.post(reverse("calendar_delete_event", args=[ev.id]))
        self.assertTrue(CalendarEvent.objects.filter(id=ev.id).exists())
