from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from courses.models import Course, Enrollment
from gradebook.grading import ensure_course_grading_setup
from gradebook.models import ComponentMark

from .models import AttendanceRecord, AttendanceSession

User = get_user_model()


class AttendanceAppTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="att_teacher",
            password="Password123!",
            role=User.TEACHER,
            first_name="Shamihul",
            last_name="Limon",
        )
        self.other_teacher = User.objects.create_user(
            username="att_other_t",
            password="Password123!",
            role=User.TEACHER,
            first_name="Other",
        )
        self.s1 = User.objects.create_user(
            username="att_s1",
            password="Password123!",
            role=User.STUDENT,
            first_name="Mehedi",
            student_id="232-115-005",
        )
        self.s2 = User.objects.create_user(
            username="att_s2",
            password="Password123!",
            role=User.STUDENT,
            first_name="Hasan",
            student_id="232-115-012",
        )
        self.course = Course.objects.create(
            teacher=self.teacher,
            title="Project",
            subject_code="CSE-300",
            semester="1.2",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=self.course, student=self.s1)
        Enrollment.objects.create(course=self.course, student=self.s2)
        ensure_course_grading_setup(self.course)

    def test_teacher_save_edit_sync_and_student_readonly(self):
        self.client.force_login(self.teacher)
        save_url = reverse("attendance_save_session", args=[self.course.id])

        # Day 1: s1 Present, s2 Late (0.5)
        resp = self.client.post(
            save_url,
            {
                "date": "2026-12-20",
                "topic": "Sprint 1",
                f"status_{self.s1.id}": "P",
                f"status_{self.s2.id}": "L",
            },
        )
        self.assertRedirects(
            resp, f"{reverse('course_detail', args=[self.course.id])}?tab=attendance"
        )
        # Day 2: s1 Present, s2 Absent
        self.client.post(
            save_url,
            {
                "date": "2026-12-26",
                "topic": "Sprint 2",
                f"status_{self.s1.id}": "P",
                f"status_{self.s2.id}": "A",
            },
        )
        self.assertEqual(AttendanceSession.objects.filter(course=self.course).count(), 2)

        # Sync to Attendance (10) marks: s1 = 10.00, s2 = (0.5/2)*10 = 2.50
        sync_resp = self.client.post(
            reverse("attendance_sync_marks", args=[self.course.id])
        )
        self.assertRedirects(
            sync_resp, f"{reverse('course_detail', args=[self.course.id])}?tab=marks"
        )
        att_comp = self.course.assessment_components.get(name="Attendance")
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s1).score,
            Decimal("10.00"),
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("2.50"),
        )

        # Edit Day 2: change s2 Absent -> Present -> re-sync -> 7.50
        day2 = AttendanceSession.objects.get(topic="Sprint 2")
        self.client.post(
            reverse("attendance_edit_session", args=[day2.id]),
            {
                "date": "2026-12-26",
                "topic": "Sprint 2 Updated",
                f"status_{self.s1.id}": "P",
                f"status_{self.s2.id}": "P",
            },
        )
        self.assertEqual(
            AttendanceRecord.objects.get(session=day2, student=self.s2).status, "P"
        )
        self.client.post(reverse("attendance_sync_marks", args=[self.course.id]))
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("7.50"),
        )

        # Student sees own read-only attendance (cannot save/sync/delete)
        self.client.force_login(self.s1)
        stu_page = self.client.get(
            f"{reverse('course_detail', args=[self.course.id])}?tab=attendance"
        )
        self.assertEqual(stu_page.status_code, 200)
        self.assertContains(stu_page, "100%")
        self.assertContains(stu_page, "Sprint 2 Updated")
        self.assertNotContains(stu_page, "Save Attendance")
        self.client.post(reverse("attendance_delete_session", args=[day2.id]))
        self.assertTrue(AttendanceSession.objects.filter(id=day2.id).exists())

        # Other teacher cannot take attendance
        self.client.force_login(self.other_teacher)
        self.client.post(
            save_url,
            {"date": "2026-12-27", "topic": "Hack", f"status_{self.s1.id}": "A"},
        )
        self.assertEqual(AttendanceSession.objects.filter(course=self.course).count(), 2)

    def test_auto_sync_protected_delete_and_manual_override(self):
        self.client.force_login(self.teacher)
        save_url = reverse("attendance_save_session", args=[self.course.id])
        att_comp = self.course.assessment_components.get(name="Attendance")

        # 1. Saving attendance auto-syncs into Marks immediately (no manual Sync click!)
        self.client.post(
            save_url,
            {
                "date": "2026-12-20",
                "topic": "Lecture 1",
                f"status_{self.s1.id}": "P",
                f"status_{self.s2.id}": "L",
            },
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s1).score,
            Decimal("10.00"),
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("5.00"),
        )

        # 2. Teacher can delete Attendance if desired, and re-adding auto-syncs existing records
        self.client.post(reverse("gradebook_delete_component", args=[att_comp.id]))
        self.assertFalse(
            self.course.assessment_components.filter(id=att_comp.id).exists()
        )
        self.client.post(
            reverse("gradebook_add_component", args=[self.course.id]),
            {"name": "Attendance", "category": "continuous", "max_marks": "10"},
        )
        att_comp = self.course.assessment_components.get(name="Attendance")
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s1).score,
            Decimal("10.00"),
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("5.00"),
        )

        # 3. Teacher can manually edit a student's Attendance mark inside Marks tab
        self.client.post(
            reverse("gradebook_save_marks", args=[self.course.id]),
            {f"mark_{self.s2.id}_{att_comp.id}": "9.5"},
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("9.50"),
        )

        # 4. Adding & deleting a session auto-updates marks cleanly
        self.client.post(
            save_url,
            {
                "date": "2026-12-21",
                "topic": "Lecture 2",
                f"status_{self.s1.id}": "P",
                f"status_{self.s2.id}": "A",
            },
        )
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("2.50"),  # (0.5/2)*10 = 2.50
        )
        lec2 = AttendanceSession.objects.get(topic="Lecture 2")
        self.client.post(reverse("attendance_delete_session", args=[lec2.id]))
        self.assertEqual(
            ComponentMark.objects.get(component=att_comp, student=self.s2).score,
            Decimal("5.00"),  # back to (0.5/1)*10 = 5.00
        )

    def test_round_up_half_attendance_marks(self):
        from .services import round_up_half

        self.assertEqual(round_up_half("6.51", "10"), Decimal("7.00"))
        self.assertEqual(round_up_half("6.49", "10"), Decimal("6.50"))
        self.assertEqual(round_up_half("6.43", "10"), Decimal("6.50"))
        self.assertEqual(round_up_half("5.99", "10"), Decimal("6.00"))
        self.assertEqual(round_up_half("6.00", "10"), Decimal("6.00"))
        self.assertEqual(round_up_half("6.50", "10"), Decimal("6.50"))
        self.assertEqual(round_up_half("10.00", "10"), Decimal("10.00"))
        self.assertEqual(round_up_half("0.00", "10"), Decimal("0.00"))
