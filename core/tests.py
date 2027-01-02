from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from classcalendar.models import CalendarEvent
from courses.models import (
    Announcement,
    Assignment,
    Course,
    Enrollment,
    StudyMaterial,
    Submission,
)
from quiz.models import Quiz

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PdfPreviewAndSearchTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="t5_teacher",
            email="t5_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.other_teacher = User.objects.create_user(
            username="t5_other_teacher",
            email="t5_other_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.student_a = User.objects.create_user(
            username="t5_student_a",
            email="t5_student_a@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-501",
        )
        self.student_b = User.objects.create_user(
            username="t5_student_b",
            email="t5_student_b@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-502",
        )
        self.outsider = User.objects.create_user(
            username="t5_outsider",
            email="t5_outsider@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-503",
        )
        self.course = Course.objects.create(
            title="Algorithms Design",
            subject_code="CSE-211",
            description="Graph algorithms and dynamic programming",
            semester="2.1",
            credits=Decimal("3.0"),
            teacher=self.teacher,
        )
        self.secret_course = Course.objects.create(
            title="Secret Graph Seminar",
            subject_code="CSE-499",
            description="Hidden graph course",
            semester="4.1",
            credits=Decimal("3.0"),
            teacher=self.other_teacher,
        )
        Enrollment.objects.create(course=self.course, student=self.student_a)
        Enrollment.objects.create(course=self.course, student=self.student_b)

    def test_pdf_preview_permissions_and_non_pdf_fallback(self):
        mat_pdf = StudyMaterial.objects.create(
            course=self.course,
            uploaded_by=self.teacher,
            title="Graph Slides",
            file=SimpleUploadedFile("slides.pdf", b"%PDF-1.4\n%test", content_type="application/pdf"),
        )
        mat_txt = StudyMaterial.objects.create(
            course=self.course,
            uploaded_by=self.teacher,
            title="Graph Notes",
            file=SimpleUploadedFile("notes.txt", b"plain text", content_type="text/plain"),
        )
        assignment = Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Graph Homework",
            instructions="Solve problems.",
            max_marks=Decimal("10.00"),
            resource_file=SimpleUploadedFile("hw.pdf", b"%PDF-1.4\n%hw", content_type="application/pdf"),
            due_date=timezone.now() + timedelta(days=3),
        )
        sub_a = Submission.objects.create(
            assignment=assignment,
            student=self.student_a,
            file=SimpleUploadedFile("student_a.pdf", b"%PDF-1.4\n%ans", content_type="application/pdf"),
        )

        # Enrolled student A sees PDF.js viewer & can stream PDF bytes even with DEBUG=False
        self.client.force_login(self.student_a)
        for kind, obj_id in [("material", mat_pdf.id), ("assignment", assignment.id), ("submission", sub_a.id)]:
            r = self.client.get(reverse("pdf_preview", args=[kind, obj_id]))
            self.assertEqual(r.status_code, 200)
            self.assertContains(r, "pdf.min.js")
            stream = self.client.get(reverse("pdf_file_stream", args=[kind, obj_id]))
            self.assertEqual(stream.status_code, 200)
            self.assertEqual(stream["Content-Type"], "application/pdf")
            stream.close()

        # Student B CANNOT stream Student A's submission
        self.client.force_login(self.student_b)
        self.assertEqual(self.client.get(reverse("pdf_file_stream", args=["submission", sub_a.id])).status_code, 404)

        # Non-PDF shows fallback cleanly
        r_txt = self.client.get(reverse("pdf_preview", args=["material", mat_txt.id]))
        self.assertEqual(r_txt.status_code, 200)
        self.assertContains(r_txt, "Inline preview is available for PDF files")

        # Student B CANNOT preview Student A's submission
        self.client.force_login(self.student_b)
        self.assertEqual(self.client.get(reverse("pdf_preview", args=["submission", sub_a.id])).status_code, 302)

        # Teacher CAN preview Student A's submission
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("pdf_preview", args=["submission", sub_a.id])).status_code, 200)

        # Outsider & other teacher blocked from all
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse("pdf_preview", args=["material", mat_pdf.id])).status_code, 302)
        self.assertEqual(self.client.get(reverse("pdf_preview", args=["assignment", assignment.id])).status_code, 302)

        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse("pdf_preview", args=["submission", sub_a.id])).status_code, 302)

    def test_global_search_multiword_and_privacy(self):
        StudyMaterial.objects.create(
            course=self.course,
            uploaded_by=self.teacher,
            title="Graph Traversal Lecture",
            external_link="https://example.com/graph",
        )
        Announcement.objects.create(
            course=self.course,
            author=self.teacher,
            title="Graph Lab Update",
            message="Bring laptops for BFS.",
        )
        Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Graph Coloring Task",
            instructions="Use backtracking.",
            max_marks=Decimal("10.00"),
            due_date=timezone.now() + timedelta(days=2),
        )
        Quiz.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Published Graph Quiz",
            duration_minutes=15,
            due_date=timezone.now() + timedelta(days=2),
            is_published=True,
        )
        Quiz.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Hidden Graph Draft Quiz",
            duration_minutes=15,
            due_date=timezone.now() + timedelta(days=2),
            is_published=False,
        )
        CalendarEvent.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Graph Viva Session",
            event_type=CalendarEvent.EXAM,
            event_date=timezone.localdate(),
        )

        # Teacher sees all 6 types, NOT other teacher's course
        self.client.force_login(self.teacher)
        t_res = self.client.get(f"{reverse('global_search')}?q=graph")
        self.assertEqual(t_res.status_code, 200)
        self.assertContains(t_res, "Algorithms Design")
        self.assertContains(t_res, "Graph Traversal Lecture")
        self.assertContains(t_res, "Graph Lab Update")
        self.assertContains(t_res, "Graph Coloring Task")
        self.assertContains(t_res, "Published Graph Quiz")
        self.assertContains(t_res, "Hidden Graph Draft Quiz")
        self.assertContains(t_res, "Graph Viva Session")
        self.assertNotContains(t_res, "Secret Graph Seminar")

        # Multi-word search ("graph algo") matches Algorithms Design
        mw = self.client.get(f"{reverse('global_search')}?q=graph+algo")
        self.assertContains(mw, "Algorithms Design")

        # Student sees published quiz only, NOT draft quiz, NOT secret course
        self.client.force_login(self.student_a)
        s_res = self.client.get(f"{reverse('global_search')}?q=graph")
        self.assertContains(s_res, "Published Graph Quiz")
        self.assertNotContains(s_res, "Hidden Graph Draft Quiz")
        self.assertNotContains(s_res, "Secret Graph Seminar")

        # Type filter tab limits rendered results cleanly
        q_only = self.client.get(f"{reverse('global_search')}?q=graph&type=quizzes")
        self.assertContains(q_only, "Published Graph Quiz")
        self.assertNotContains(q_only, "Graph Coloring Task")

    def test_upload_blocks_dangerous_extensions(self):
        from courses.forms import StudyMaterialForm, SubmissionForm

        for bad_name in ("evil.html", "xss.svg", "shell.php", "run.exe"):
            m_form = StudyMaterialForm(
                data={"title": "Test"},
                files={"file": SimpleUploadedFile(bad_name, b"<script>alert(1)</script>")},
            )
            self.assertFalse(m_form.is_valid(), f"{bad_name} should be blocked")

            s_form = SubmissionForm(
                data={"comment": "hi"},
                files={"file": SimpleUploadedFile(bad_name, b"bad")},
            )
            self.assertFalse(s_form.is_valid(), f"{bad_name} should be blocked")

        ok_form = StudyMaterialForm(
            data={"title": "Lecture PDF"},
            files={"file": SimpleUploadedFile("lec.pdf", b"%PDF-1.4\n%ok")},
        )
        self.assertTrue(ok_form.is_valid())

    def test_split_settings_and_postgresql_database_url(self):
        from metroclass.settings import local, production
        from metroclass.settings.base import parse_database_url

        # Default falls back cleanly to SQLite
        sqlite_cfg = parse_database_url("")
        self.assertEqual(sqlite_cfg["ENGINE"], "django.db.backends.sqlite3")

        # PostgreSQL URL parses cleanly including port and sslmode
        pg_cfg = parse_database_url(
            "postgresql://metro_user:s3cr3t@db.example.com:5433/metroclass?sslmode=require"
        )
        self.assertEqual(pg_cfg["ENGINE"], "django.db.backends.postgresql")
        self.assertEqual(pg_cfg["NAME"], "metroclass")
        self.assertEqual(pg_cfg["USER"], "metro_user")
        self.assertEqual(pg_cfg["PASSWORD"], "s3cr3t")
        self.assertEqual(pg_cfg["HOST"], "db.example.com")
        self.assertEqual(pg_cfg["PORT"], "5433")
        self.assertEqual(pg_cfg["OPTIONS"], {"sslmode": "require"})

        # Local vs Production split settings flags
        self.assertTrue(local.DEBUG)
        self.assertFalse(production.DEBUG)
        self.assertTrue(production.SESSION_COOKIE_SECURE)
        self.assertTrue(production.CSRF_COOKIE_SECURE)
        self.assertEqual(production.SECURE_HSTS_SECONDS, 31536000)
