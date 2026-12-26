from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from courses.models import Assignment, Course, CourseGroup, Enrollment, Submission
from notifications.models import Notification

from .grading import (
    calculate_cgpa,
    calculate_ct_score,
    calculate_student_course_summary,
    ensure_course_grading_setup,
    get_ugc_grade,
)
from .models import ComponentMark, CourseGradingConfig

User = get_user_model()


class GradebookMathTests(TestCase):
    def test_ugc_grade_scale_boundaries(self):
        self.assertEqual(get_ugc_grade(80), ("A+", Decimal("4.00")))
        self.assertEqual(get_ugc_grade(79.5), ("A", Decimal("3.75")))
        self.assertEqual(get_ugc_grade(70), ("A-", Decimal("3.50")))
        self.assertEqual(get_ugc_grade(65), ("B+", Decimal("3.25")))
        self.assertEqual(get_ugc_grade(60), ("B", Decimal("3.00")))
        self.assertEqual(get_ugc_grade(55), ("B-", Decimal("2.75")))
        self.assertEqual(get_ugc_grade(50), ("C+", Decimal("2.50")))
        self.assertEqual(get_ugc_grade(45), ("C", Decimal("2.25")))
        self.assertEqual(get_ugc_grade(40), ("D", Decimal("2.00")))
        self.assertEqual(get_ugc_grade(39.99), ("F", Decimal("0.00")))

    def test_ct_policies_and_normalization(self):
        pairs = [(12, 20), (18, 20), (8, 10)]  # 12, 18, 16 out of 20
        self.assertEqual(
            calculate_ct_score(pairs, CourseGradingConfig.BEST_1, 20),
            Decimal("18.00"),
        )
        self.assertEqual(
            calculate_ct_score(pairs, CourseGradingConfig.BEST_2_AVG, 20),
            Decimal("17.00"),
        )
        self.assertEqual(
            calculate_ct_score(pairs, CourseGradingConfig.ALL_AVG, 20),
            Decimal("15.33"),
        )

    def test_credit_weighted_cgpa(self):
        cgpa = calculate_cgpa(
            [
                {"gpa": Decimal("4.00"), "credits": Decimal("3.0")},
                {"gpa": Decimal("3.00"), "credits": Decimal("1.5")},
            ]
        )
        self.assertEqual(cgpa, Decimal("3.67"))


class GradebookWorkflowTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="gb_teacher",
            password="Password123!",
            role=User.TEACHER,
            first_name="Prof",
        )
        self.student = User.objects.create_user(
            username="gb_student",
            password="Password123!",
            role=User.STUDENT,
            first_name="Ayesha",
            student_id="232-115-701",
        )
        self.other_student = User.objects.create_user(
            username="gb_other",
            password="Password123!",
            role=User.STUDENT,
            first_name="Other",
            student_id="232-115-702",
        )
        self.course = Course.objects.create(
            teacher=self.teacher,
            title="Web Eng",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=self.course, student=self.student)
        self.config = ensure_course_grading_setup(self.course)
        self.comps = {c.name: c for c in self.course.assessment_components.all()}

    def test_fixed_60_40_pass_fail_thresholds(self):
        components = list(self.course.assessment_components.all())

        # Case 1: 59/60 Semester + 15/40 Final = 74/100 BUT failed Final (<16/40) -> F (0.00)!
        marks_fail_final = {
            self.comps["Attendance"].id: Decimal("10"),
            self.comps["Viva"].id: Decimal("10"),
            self.comps["Assignment"].id: Decimal("10"),
            self.comps["CT 1"].id: Decimal("20"),
            self.comps["CT 2"].id: Decimal("18"),  # avg = 19
            self.comps["Project"].id: Decimal("10"),  # sem = 59/60
            self.comps["Final Exam"].id: Decimal("15"),  # < 16!
        }
        res1 = calculate_student_course_summary(components, marks_fail_final, self.config)
        self.assertEqual(res1["letter_grade"], "F")
        self.assertEqual(res1["gpa"], Decimal("0.00"))
        self.assertIn("16/40", res1["fail_reason"])

        # Case 2: 20/60 Semester + 35/40 Final = 55/100 BUT failed Semester (<24/60) -> F (0.00)!
        marks_fail_sem = {
            self.comps["Attendance"].id: Decimal("5"),
            self.comps["Viva"].id: Decimal("5"),
            self.comps["CT 1"].id: Decimal("10"),  # sem = 20/60 < 24!
            self.comps["Final Exam"].id: Decimal("35"),
        }
        res2 = calculate_student_course_summary(components, marks_fail_sem, self.config)
        self.assertEqual(res2["letter_grade"], "F")
        self.assertEqual(res2["gpa"], Decimal("0.00"))
        self.assertIn("24/60", res2["fail_reason"])

        # Case 3: Exactly 24/60 + 16/40 = 40/100 -> PASS with D (2.00)!
        marks_exact_pass = {
            self.comps["Attendance"].id: Decimal("10"),
            self.comps["Viva"].id: Decimal("4"),
            self.comps["CT 1"].id: Decimal("10"),  # sem = 24/60
            self.comps["Final Exam"].id: Decimal("16"),  # exact pass!
        }
        res3 = calculate_student_course_summary(components, marks_exact_pass, self.config)
        self.assertTrue(res3["passed_semester"])
        self.assertTrue(res3["passed_final"])
        self.assertEqual(res3["letter_grade"], "D")
        self.assertEqual(res3["gpa"], Decimal("2.00"))
        self.assertIsNone(res3["fail_reason"])

    def test_marks_tab_lives_inside_course_page_and_sidebar_is_clean(self):
        self.client.force_login(self.teacher)
        save_url = reverse("gradebook_save_marks", args=[self.course.id])

        # Teacher saves marks inside course page (invalid > max score rejected)
        resp = self.client.post(
            save_url,
            {
                f"mark_{self.student.id}_{self.comps['CT 1'].id}": "18",
                f"mark_{self.student.id}_{self.comps['CT 2'].id}": "14",
                f"mark_{self.student.id}_{self.comps['Final Exam'].id}": "35",
                f"mark_{self.student.id}_{self.comps['Attendance'].id}": "99",
            },
        )
        self.assertRedirects(
            resp, f"{reverse('course_detail', args=[self.course.id])}?tab=marks"
        )
        self.assertFalse(
            ComponentMark.objects.filter(
                component=self.comps["Attendance"], student=self.student
            ).exists()
        )

        # Publish ONLY CT 1 -> notifies student
        self.client.post(
            reverse("gradebook_toggle_publish", args=[self.comps["CT 1"].id])
        )
        self.assertEqual(Notification.objects.filter(recipient=self.student).count(), 1)

        # Sidebar must NOT contain standalone Marks & Grades / Marks & CGPA link
        teacher_page = self.client.get(
            f"{reverse('course_detail', args=[self.course.id])}?tab=marks"
        )
        self.assertEqual(teacher_page.status_code, 200)
        self.assertNotContains(teacher_page, "Marks &amp; Grades")
        self.assertContains(teacher_page, "CT Settings" if False else "mc-group-rule-trigger")
        self.assertContains(teacher_page, "Class Test")
        self.assertNotContains(teacher_page, "→ CT")
        self.assertContains(teacher_page, "Course Marks")
        self.assertNotContains(teacher_page, "60 Allocated:")

        # Student sees CT 1 (18.00) in course Marks tab, NOT hidden CT 2 (14) or Final (35)
        self.client.force_login(self.student)
        student_page = self.client.get(
            f"{reverse('course_detail', args=[self.course.id])}?tab=marks"
        )
        self.assertEqual(student_page.status_code, 200)
        self.assertNotContains(student_page, "Marks &amp; CGPA")
        self.assertContains(student_page, "18.00")
        self.assertNotContains(student_page, "14.00")
        self.assertNotContains(student_page, "35.00")

        # Cannot delete fixed Final Exam (40 marks)
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("gradebook_delete_component", args=[self.comps["Final Exam"].id])
        )
        self.assertTrue(
            self.course.assessment_components.filter(name="Final Exam").exists()
        )

    def test_course_credits_saved_on_create_and_used_in_analytics_cgpa(self):
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("create_course"),
            {
                "title": "Database Lab",
                "subject_code": "CSE-204",
                "description": "SQL lab",
                "credits": "1.5",
                "accent_color": "#1b2a6b",
            },
        )
        new_course = Course.objects.get(title="Database Lab")
        self.assertEqual(new_course.credits, Decimal("1.5"))

        # Complete marks for Web Eng (3.0 credits -> 85/100 -> A+, 4.00)
        values = {
            "Attendance": "9",
            "Viva": "8",
            "Assignment": "9",
            "CT 1": "18",
            "CT 2": "16",
            "CT 3": "12",
            "Project": "9",
            "Final Exam": "33",
        }
        for name, score in values.items():
            ComponentMark.objects.create(
                component=self.comps[name],
                student=self.student,
                score=Decimal(score),
            )
            self.comps[name].is_published = True
            self.comps[name].save(update_fields=["is_published"])

        # Add submissions for Analytics ORM test
        a1 = Assignment.objects.create(
            course=self.course,
            created_by=self.teacher,
            title="Portfolio",
            instructions="Build site",
            due_date=timezone.now() + timedelta(days=4),
        )
        Submission.objects.create(
            assignment=a1,
            student=self.student,
            file="submissions/p.txt",
            score=90,
            graded_at=timezone.now(),
        )

        # Student sees CGPA 4.00 inside Analytics
        self.client.force_login(self.student)
        ana_resp = self.client.get(reverse("analytics_dashboard"))
        self.assertEqual(ana_resp.status_code, 200)
        self.assertEqual(ana_resp.context["cgpa"], Decimal("4.00"))
        self.assertContains(ana_resp, "A+")


class TranscriptAndRetakeTests(TestCase):
    def setUp(self):
        self.teacher_a = User.objects.create_user(
            username="tr_teacher_a",
            password="Password123!",
            role=User.TEACHER,
            first_name="Prof",
            last_name="Abu",
        )
        self.teacher_b = User.objects.create_user(
            username="tr_teacher_b",
            password="Password123!",
            role=User.TEACHER,
            first_name="Prof",
            last_name="Raisa",
        )
        self.student_59 = User.objects.create_user(
            username="tr_stu_59",
            password="Password123!",
            role=User.STUDENT,
            first_name="Mehedi",
            student_id="232-115-005",
        )
        self.student_60 = User.objects.create_user(
            username="tr_stu_60",
            password="Password123!",
            role=User.STUDENT,
            first_name="Nadia",
            student_id="232-115-060",
        )
        self.batch_59 = CourseGroup.objects.create(teacher=self.teacher_a, name="Batch 59")
        self.batch_60 = CourseGroup.objects.create(teacher=self.teacher_b, name="Batch 60")
        self.batch_62 = CourseGroup.objects.create(teacher=self.teacher_b, name="Batch 62")

    def _publish_marks(self, course, student, sem_total, final_mark):
        ensure_course_grading_setup(course)
        comps = {c.name: c for c in course.assessment_components.all()}
        # Use Attendance (10) + Viva (10) + Project (10) + Assignment (10) + CT 1 (20) cleanly
        remaining = Decimal(sem_total)
        for name in ["Attendance", "Viva", "Assignment", "Project", "CT 1"]:
            comp = comps[name]
            give = min(remaining, comp.max_marks)
            if give > 0:
                ComponentMark.objects.create(component=comp, student=student, score=give)
            remaining -= give
            comp.is_published = True
            comp.save(update_fields=["is_published"])
        final_comp = comps["Final Exam"]
        ComponentMark.objects.create(
            component=final_comp, student=student, score=Decimal(final_mark)
        )
        final_comp.is_published = True
        final_comp.save(update_fields=["is_published"])

    def test_course_create_saves_subject_code_uppercased_and_semester(self):
        self.client.force_login(self.teacher_a)
        resp = self.client.post(
            reverse("create_course"),
            {
                "title": "Bangla",
                "subject_code": " ged-101 ",
                "credits": "3.0",
                "semester": "1.1",
                "group": self.batch_59.id,
                "description": "Intro Bangla",
                "accent_color": "#1b2a6b",
            },
        )
        self.assertEqual(resp.status_code, 302)
        course = Course.objects.get(title="Bangla")
        self.assertEqual(course.subject_code, "GED-101")
        self.assertEqual(course.semester, "1.1")
        self.assertEqual(course.group, self.batch_59)

    def test_same_subject_different_batch_semester_and_archived_visible(self):
        c59 = Course.objects.create(
            teacher=self.teacher_a,
            title="Bangla",
            subject_code="ged-101",
            semester="1.1",
            group=self.batch_59,
            credits=Decimal("3.0"),
            is_archived=True,  # Finished & archived!
        )
        c60 = Course.objects.create(
            teacher=self.teacher_b,
            title="Bangla",
            subject_code="GED-101",
            semester="1.2",
            group=self.batch_60,
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c59, student=self.student_59)
        Enrollment.objects.create(course=c60, student=self.student_60)

        self._publish_marks(c59, self.student_59, 48, 32)  # 80 -> A+ (4.00)
        self._publish_marks(c60, self.student_60, 42, 28)  # 70 -> A- (3.50)

        # Student 59 still sees archived 1.1 Bangla on Results & CGPA
        self.client.force_login(self.student_59)
        resp59 = self.client.get(reverse("student_results"))
        self.assertEqual(resp59.status_code, 200)
        self.assertContains(resp59, "GED-101")
        self.assertContains(resp59, "Completed")
        self.assertContains(resp59, "Results &amp; CGPA")
        self.assertNotContains(resp59, "chart.js")
        self.assertEqual(resp59.context["transcript"]["cgpa"], Decimal("4.00"))

        # Student 60 sees 1.2 Bangla cleanly with no conflict
        self.client.force_login(self.student_60)
        resp60 = self.client.get(reverse("student_results"))
        self.assertEqual(resp60.context["transcript"]["cgpa"], Decimal("3.50"))
        self.assertEqual(resp60.context["transcript"]["semesters"][0]["code"], "1.2")

    def test_retake_across_teacher_and_batch_replaces_old_fail_in_cgpa(self):
        # 1.1 Bangla: 80/100 -> A+ (4.00)
        c11 = Course.objects.create(
            teacher=self.teacher_a,
            title="Bangla",
            subject_code="GED-101",
            semester="1.1",
            group=self.batch_59,
            credits=Decimal("3.0"),
            is_archived=True,
        )
        # 2.1 Data & Algo (first attempt): failed final 15/40 -> F (0.00)
        c21 = Course.objects.create(
            teacher=self.teacher_a,
            title="Data & Algorithms",
            subject_code="CSE-211",
            semester="2.1",
            group=self.batch_59,
            credits=Decimal("3.0"),
            is_archived=True,
        )
        # 3.2 Data & Algo (retake with different teacher & batch): 65/100 -> B+ (3.25)
        c32 = Course.objects.create(
            teacher=self.teacher_b,
            title="Data & Algorithms",
            subject_code="cse-211",
            semester="3.2",
            group=self.batch_62,
            credits=Decimal("3.0"),
        )
        for c in (c11, c21, c32):
            Enrollment.objects.create(course=c, student=self.student_59)

        self._publish_marks(c11, self.student_59, 48, 32)  # A+ 4.00
        self._publish_marks(c21, self.student_59, 40, 15)  # F 0.00 (<16 final)
        self._publish_marks(c32, self.student_59, 40, 25)  # B+ 3.25

        self.client.force_login(self.student_59)
        resp = self.client.get(reverse("student_results"))
        self.assertEqual(resp.status_code, 200)
        tr = resp.context["transcript"]

        # Final CGPA excludes old F: (4.00*3 + 3.25*3) / 6 = 3.63
        self.assertEqual(tr["cgpa"], Decimal("3.63"))
        self.assertEqual(tr["completed_credits"], Decimal("6.0"))
        self.assertEqual(tr["unique_completed_count"], 2)
        self.assertEqual(tr["retakes_replaced"], 1)

        # Semesters show historical SGPA & running CGPA
        sem_map = {s["code"]: s for s in tr["semesters"]}
        self.assertEqual(sem_map["1.1"]["sgpa"], Decimal("4.00"))
        self.assertEqual(sem_map["1.1"]["running_cgpa"], Decimal("4.00"))
        self.assertEqual(sem_map["2.1"]["sgpa"], Decimal("0.00"))
        self.assertEqual(sem_map["2.1"]["running_cgpa"], Decimal("2.00"))
        self.assertEqual(sem_map["3.2"]["sgpa"], Decimal("3.25"))
        self.assertEqual(sem_map["3.2"]["running_cgpa"], Decimal("3.63"))

        self.assertContains(resp, "Retaken in 3.2")
        self.assertContains(resp, "Retake")
        self.assertEqual(
            self.client.get(reverse("analytics_dashboard")).context["cgpa"],
            Decimal("3.63"),
        )

    def test_results_page_hides_unpublished_marks_and_teacher_redirects(self):
        c = Course.objects.create(
            teacher=self.teacher_a,
            title="Algorithms",
            subject_code="CSE-222",
            semester="2.2",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c, student=self.student_59)
        ensure_course_grading_setup(c)
        final_comp = c.assessment_components.get(name="Final Exam")
        ComponentMark.objects.create(
            component=final_comp, student=self.student_59, score=Decimal("38")
        )
        # Keep unpublished!
        self.client.force_login(self.student_59)
        resp = self.client.get(reverse("student_results"))
        self.assertNotContains(resp, "38.00")
        self.assertIsNone(resp.context["transcript"]["cgpa"])

        # Teacher does not see student Results & CGPA link and gets redirected
        self.client.force_login(self.teacher_a)
        t_resp = self.client.get(reverse("student_results"))
        self.assertRedirects(t_resp, reverse("my_courses"))
        t_courses = self.client.get(reverse("my_courses"))
        self.assertNotContains(t_courses, "Results &amp; CGPA")
        self.assertNotContains(t_courses, "Marks &amp; Grades")

    def test_student_all_courses_shows_semesters_no_archive_and_retake_semester(self):
        c11_old = Course.objects.create(
            teacher=self.teacher_a,
            title="Differential Calculus",
            subject_code="MAT-101",
            semester="1.1",
            group=self.batch_59,
            credits=Decimal("3.0"),
            is_archived=True,
        )
        c11_batch2 = Course.objects.create(
            teacher=self.teacher_b,
            title="Differential Calculus",
            subject_code="MAT-101",
            semester="1.1",
            group=self.batch_60,
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c11_old, student=self.student_59)
        self._publish_marks(c11_old, self.student_59, 36, 12)  # F (<16 final)

        # student_59 joins Batch 2's 1.1 MAT-101 with retake_semester=1.2
        self.client.force_login(self.student_59)
        join_resp = self.client.post(
            reverse("join_course"),
            {"course_code": c11_batch2.course_code, "retake_semester": "1.2"},
        )
        self.assertRedirects(join_resp, reverse("my_courses"))

        # student_59 sees BOTH 1.1 and 1.2 on All Courses (no archive!)
        all_resp = self.client.get(reverse("my_courses"))
        self.assertEqual(all_resp.status_code, 200)
        tab_codes = [t["code"] for t in all_resp.context["student_semester_tabs"]]
        self.assertEqual(tab_codes, ["1.1", "1.2"])
        self.assertContains(all_resp, "Retaken in 1.2")
        self.assertContains(all_resp, "Retake")

        # Student archive redirects to All Courses; Settings hides archive card
        self.assertRedirects(
            self.client.get(reverse("archived_courses")), reverse("my_courses")
        )
        settings_resp = self.client.get(reverse("edit_profile"))
        self.assertNotContains(settings_resp, "View Archived Courses")

        # Batch 2 student still sees MAT-101 under 1.1
        Enrollment.objects.create(course=c11_batch2, student=self.student_60)
        self.client.force_login(self.student_60)
        b2_resp = self.client.get(reverse("my_courses"))
        self.assertEqual(
            [t["code"] for t in b2_resp.context["student_semester_tabs"]], ["1.1"]
        )

    def test_bugfixes_archive_guard_group_duplicate_limits_email_and_register(self):
        # 1. Archived course cannot be left by student or posted to by teacher
        arch = Course.objects.create(
            teacher=self.teacher_a,
            title="Past Course",
            subject_code="CSE-101",
            semester="1.1",
            credits=Decimal("3.0"),
            is_archived=True,
        )
        Enrollment.objects.create(course=arch, student=self.student_59)
        self.client.force_login(self.student_59)
        self.client.post(reverse("leave_course", args=[arch.id]))
        self.assertTrue(
            Enrollment.objects.filter(course=arch, student=self.student_59).exists()
        )
        # Register redirects already-logged-in user
        self.assertRedirects(
            self.client.get(reverse("register")), reverse("dashboard")
        )

        # 2. Renaming group to existing name shows form error (no 500 crash)
        g2 = CourseGroup.objects.create(teacher=self.teacher_a, name="Batch 99")
        self.client.force_login(self.teacher_a)
        dup_resp = self.client.post(
            reverse("edit_course_group", args=[g2.id]), {"name": "Batch 59"}
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, "already have a group with this name")

        # 3. Server-side Semester 60 cap prevents allocating > 60
        active = Course.objects.create(
            teacher=self.teacher_a,
            title="Active Course",
            subject_code="CSE-200",
            semester="1.2",
            credits=Decimal("3.0"),
        )
        ensure_course_grading_setup(active)  # 60/60 allocated by defaults
        self.client.post(
            reverse("gradebook_add_component", args=[active.id]),
            {"name": "Extra Quiz", "category": "continuous", "max_marks": "10"},
        )
        self.assertFalse(active.assessment_components.filter(name="Extra Quiz").exists())

        # 4. Credits > 10 rejected server-side
        bad_course_resp = self.client.post(
            reverse("create_course"),
            {
                "title": "Bad Credits",
                "credits": "99",
                "accent_color": "#1b2a6b",
            },
        )
        self.assertEqual(bad_course_resp.status_code, 200)
        self.assertFalse(Course.objects.filter(title="Bad Credits").exists())

        # 5. Improvement retake on a passing grade (D) shows Retaken in 1.2 while running
        c_pass = Course.objects.create(
            teacher=self.teacher_a,
            title="English",
            subject_code="ENG-101",
            semester="1.1",
            credits=Decimal("2.0"),
            is_archived=True,
        )
        c_retake = Course.objects.create(
            teacher=self.teacher_b,
            title="English",
            subject_code="ENG-101",
            semester="1.1",
            credits=Decimal("2.0"),
        )
        Enrollment.objects.create(course=c_pass, student=self.student_60)
        self._publish_marks(c_pass, self.student_60, 24, 16)  # D (2.00)
        Enrollment.objects.create(
            course=c_retake, student=self.student_60, retake_semester="1.2"
        )
        self.client.force_login(self.student_60)
        tr_resp = self.client.get(reverse("student_results"))
        self.assertContains(tr_resp, "Retaken in 1.2")

        # 6. Duplicate email rejected on registration (case-insensitive)
        from accounts.forms import UserRegistrationForm

        self.student_59.email = "Unique@Example.com"
        self.student_59.save(update_fields=["email"])
        form = UserRegistrationForm(
            data={
                "first_name": "New",
                "last_name": "User",
                "username": "new_unique_u",
                "email": "unique@example.com",
                "role": User.STUDENT,
                "student_id": "232-115-999",
                "password1": "StrongPass!99",
                "password2": "StrongPass!99",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_teacher_confirm_locks_regular_and_retake_students(self):
        c_retake = Course.objects.create(
            teacher=self.teacher_a,
            title="Calculus",
            subject_code="MAT-101",
            semester="1.1",
            credits=Decimal("3.0"),
        )
        enr_reg = Enrollment.objects.create(course=c_retake, student=self.student_60)
        enr_ret = Enrollment.objects.create(
            course=c_retake, student=self.student_59, retake_semester="1.2"
        )

        # Pending student sees Leave Course and can leave before confirmation
        self.client.force_login(self.student_60)
        self.assertContains(
            self.client.get(reverse("course_detail", args=[c_retake.id])), "Leave Course"
        )
        # Other teacher cannot confirm students
        self.client.force_login(self.teacher_b)
        self.client.post(reverse("confirm_all_enrollments", args=[c_retake.id]))
        enr_reg.refresh_from_db()
        self.assertFalse(enr_reg.is_confirmed)

        # Course teacher clicks Confirm All -> locks both regular AND retake students
        self.client.force_login(self.teacher_a)
        resp = self.client.post(reverse("confirm_all_enrollments", args=[c_retake.id]))
        self.assertRedirects(
            resp, f"{reverse('course_detail', args=[c_retake.id])}?tab=people"
        )
        enr_reg.refresh_from_db()
        enr_ret.refresh_from_db()
        self.assertTrue(enr_reg.is_confirmed)
        self.assertTrue(enr_ret.is_confirmed)

        # Neither regular nor retake student can leave once confirmed
        self.client.force_login(self.student_60)
        self.client.post(reverse("leave_course", args=[c_retake.id]))
        self.assertTrue(Enrollment.objects.filter(id=enr_reg.id).exists())
        self.assertNotContains(
            self.client.get(reverse("course_detail", args=[c_retake.id])), "Leave Course"
        )
        self.client.force_login(self.student_59)
        self.client.post(reverse("leave_course", args=[c_retake.id]))
        self.assertTrue(Enrollment.objects.filter(id=enr_ret.id).exists())
        self.assertNotContains(self.client.get(reverse("my_courses")), "Leave Course")

        # Teacher cannot remove confirmed student directly; unconfirm first, then remove
        self.client.force_login(self.teacher_a)
        self.client.post(reverse("remove_enrollment", args=[enr_reg.id]))
        self.assertTrue(Enrollment.objects.filter(id=enr_reg.id).exists())
        self.client.post(reverse("toggle_enrollment_confirm", args=[enr_reg.id]))
        enr_reg.refresh_from_db()
        self.assertFalse(enr_reg.is_confirmed)
        self.client.post(reverse("remove_enrollment", args=[enr_reg.id]))
        self.assertFalse(Enrollment.objects.filter(id=enr_reg.id).exists())

        # Retake student remains confirmed and locked
        self.assertTrue(Enrollment.objects.filter(id=enr_ret.id, is_confirmed=True).exists())

    def test_audit_9_fixes(self):
        c = Course.objects.create(
            teacher=self.teacher_a,
            title="Operating Systems",
            subject_code="CSE-311",
            semester="2.1",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c, student=self.student_59, is_confirmed=True)
        ensure_course_grading_setup(c)
        comps = {comp.name: comp for comp in c.assessment_components.all()}

        # 1. Cannot delete course with confirmed student
        self.client.force_login(self.teacher_a)
        self.client.post(reverse("delete_course", args=[c.id]))
        self.assertTrue(Course.objects.filter(id=c.id).exists())

        # 2. Duplicate component name safely handled with transaction.atomic()
        dup_comp = self.client.post(
            reverse("gradebook_add_component", args=[c.id]),
            {"name": "Attendance", "category": "continuous", "max_marks": "5"},
        )
        self.assertRedirects(
            dup_comp, f"{reverse('course_detail', args=[c.id])}?tab=marks"
        )

        # 3. NaN mark does not crash (500)
        nan_resp = self.client.post(
            reverse("gradebook_save_marks", args=[c.id]),
            {f"mark_{self.student_59.id}_{comps['CT 1'].id}": "NaN"},
        )
        self.assertRedirects(
            nan_resp, f"{reverse('course_detail', args=[c.id])}?tab=marks"
        )
        self.assertFalse(
            ComponentMark.objects.filter(
                component=comps["CT 1"], student=self.student_59
            ).exists()
        )

        # 6. Hide -> Publish does not duplicate Notifications
        self.client.post(reverse("gradebook_toggle_publish", args=[comps["CT 1"].id]))
        self.assertEqual(Notification.objects.filter(recipient=self.student_59).count(), 1)
        self.client.post(reverse("gradebook_toggle_publish", args=[comps["CT 1"].id]))  # Hide
        self.client.post(reverse("gradebook_toggle_publish", args=[comps["CT 1"].id]))  # Re-publish
        self.assertEqual(Notification.objects.filter(recipient=self.student_59).count(), 1)

        # 7. Deleting Project (10) leaves 50/60 -> shows subtle warning pill
        self.client.post(reverse("gradebook_delete_component", args=[comps["Project"].id]))
        marks_page = self.client.get(
            f"{reverse('course_detail', args=[c.id])}?tab=marks"
        )
        self.assertContains(marks_page, "50.00 / 60")

        # 5 & 4. Archiving warns if Final unpublished; Restore redirects to my_courses
        arch_resp = self.client.post(
            reverse("archive_course", args=[c.id]), follow=True
        )
        self.assertContains(arch_resp, "Final Exam marks are not published yet")
        self.assertTrue(Course.objects.get(id=c.id).is_archived)

        # 8. Cannot create/edit/delete content inside archived course
        from courses.models import Announcement

        ann = Announcement.objects.create(
            course=c, author=self.teacher_a, title="Old", message="Msg"
        )
        self.client.post(reverse("delete_announcement", args=[ann.id]))
        self.assertTrue(Announcement.objects.filter(id=ann.id).exists())

        # Restore redirects to my_courses
        rest_resp = self.client.post(reverse("restore_course", args=[c.id]))
        self.assertRedirects(rest_resp, reverse("my_courses"))
        self.assertFalse(Course.objects.get(id=c.id).is_archived)

        # 9. subject_code required on CourseForm
        no_code = self.client.post(
            reverse("create_course"),
            {
                "title": "No Code Course",
                "credits": "3.0",
                "accent_color": "#1b2a6b",
            },
        )
        self.assertEqual(no_code.status_code, 200)
        self.assertFalse(Course.objects.filter(title="No Code Course").exists())

    def test_smart_ct_weight_checkbox_sum_and_60_guard(self):
        c = Course.objects.create(
            teacher=self.teacher_a,
            title="Compiler",
            subject_code="CSE-321",
            semester="2.1",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c, student=self.student_59)
        config = ensure_course_grading_setup(c)
        comps = {comp.name: comp for comp in c.assessment_components.all()}

        # Remove Project (10) -> Semester total is 50/60 -> Final publish blocked!
        self.client.force_login(self.teacher_a)
        self.client.post(reverse("gradebook_delete_component", args=[comps["Project"].id]))
        self.client.post(reverse("gradebook_toggle_publish", args=[comps["Final Exam"].id]))
        comps["Final Exam"].refresh_from_db()
        self.assertFalse(comps["Final Exam"].is_published)

        # CT weight 40 (would make 80/60) is blocked!
        self.client.post(
            reverse("gradebook_update_config", args=[c.id]),
            {"ct_max_marks": "40", "ct_policy": CourseGradingConfig.ALL_AVG},
        )
        config.refresh_from_db()
        self.assertEqual(config.ct_max_marks, Decimal("20.00"))

        # CT weight 30 (10+10+10+30 = 60/60) succeeds!
        self.client.post(
            reverse("gradebook_update_config", args=[c.id]),
            {"ct_max_marks": "30", "ct_policy": CourseGradingConfig.ALL_AVG},
        )
        config.refresh_from_db()
        self.assertEqual(config.ct_max_marks, Decimal("30.00"))

        # Uncheck CT 3 so only CT 1 & CT 2 are included
        self.client.post(reverse("gradebook_toggle_ct", args=[comps["CT 3"].id]))
        comps["CT 3"].refresh_from_db()
        self.assertFalse(comps["CT 3"].include_in_ct)

        marks = {
            comps["CT 1"].id: Decimal("20"),
            comps["CT 2"].id: Decimal("15"),
            comps["CT 3"].id: Decimal("0"),  # excluded!
        }
        all_comps = list(c.assessment_components.all())

        # Average: (20/20 + 15/20)/2 * 30 = 26.25
        res_avg = calculate_student_course_summary(all_comps, marks, config)
        self.assertEqual(res_avg["ct_score"], Decimal("26.25"))

        # Best 1: 20/20 * 30 = 30.00
        self.client.post(
            reverse("gradebook_update_config", args=[c.id]),
            {"ct_max_marks": "30", "ct_policy": CourseGradingConfig.BEST_1},
        )
        config.refresh_from_db()
        self.assertEqual(
            calculate_student_course_summary(all_comps, marks, config)["ct_score"],
            Decimal("30.00"),
        )

        # Total / Sum (scaled): (20 + 15) / (20 + 20) * 30 = 26.25
        self.client.post(
            reverse("gradebook_update_config", args=[c.id]),
            {"ct_max_marks": "30", "ct_policy": CourseGradingConfig.SUM},
        )
        config.refresh_from_db()
        self.assertEqual(
            calculate_student_course_summary(all_comps, marks, config)["ct_score"],
            Decimal("26.25"),
        )

        # Balanced at 60/60 -> Final Exam publish succeeds!
        self.client.post(reverse("gradebook_toggle_publish", args=[comps["Final Exam"].id]))
        comps["Final Exam"].refresh_from_db()
        self.assertTrue(comps["Final Exam"].is_published)

        # Drag-and-drop reorder saves exact new order (and blocks non-owner)
        att_id = comps["Attendance"].id
        ct1_id = comps["CT 1"].id
        self.client.force_login(self.teacher_b)
        bad_reorder = self.client.post(
            reverse("gradebook_reorder_components", args=[c.id]),
            data='{"order": [' + str(ct1_id) + ',' + str(att_id) + ']}',
            content_type="application/json",
        )
        self.assertEqual(bad_reorder.status_code, 403)

        self.client.force_login(self.teacher_a)
        ok_reorder = self.client.post(
            reverse("gradebook_reorder_components", args=[c.id]),
            data='{"order": [' + str(ct1_id) + ',' + str(att_id) + ']}',
            content_type="application/json",
        )
        self.assertEqual(ok_reorder.status_code, 200)
        ordered_ids = list(c.assessment_components.values_list("id", flat=True))
        self.assertEqual(ordered_ids[:2], [ct1_id, att_id])

    def test_universal_group_rule_for_two_quizzes_and_single_assignment(self):
        from .grading import build_group_specs, get_group_rules_map

        c = Course.objects.create(
            teacher=self.teacher_a,
            title="Networking",
            subject_code="CSE-331",
            semester="2.2",
            credits=Decimal("3.0"),
        )
        Enrollment.objects.create(course=c, student=self.student_59)
        config = ensure_course_grading_setup(c)
        # Clear defaults except Attendance & Final for clean 60-mark math
        c.assessment_components.exclude(name__in=["Attendance", "Final Exam"]).delete()

        # Add 1 Assignment (10) -> single item, NO group rule created!
        self.client.force_login(self.teacher_a)
        self.client.post(
            reverse("gradebook_add_component", args=[c.id]),
            {"name": "Assignment", "category": "continuous", "max_marks": "10"},
        )
        # Add 2 Quizzes (each 20) -> auto-grouped into Quiz!
        self.client.post(
            reverse("gradebook_add_component", args=[c.id]),
            {"name": "Quiz 1", "category": "continuous", "max_marks": "20"},
        )
        self.client.post(
            reverse("gradebook_add_component", args=[c.id]),
            {"name": "Quiz 2", "category": "continuous", "max_marks": "20"},
        )
        groups, _ = build_group_specs(
            list(c.assessment_components.all()), config, get_group_rules_map(c)
        )
        self.assertEqual([g["key"] for g in groups], ["quiz"])  # Assignment stays single!

        # Update Quiz group rule: Counts As = 20, Rule = Best 1
        self.client.post(
            reverse("gradebook_update_group_rule", args=[c.id, "quiz"]),
            {"max_marks": "20", "policy": "best_1"},
        )
        q1 = c.assessment_components.get(name="Quiz 1")
        q2 = c.assessment_components.get(name="Quiz 2")
        res = calculate_student_course_summary(
            list(c.assessment_components.all()),
            {q1.id: Decimal("18"), q2.id: Decimal("10")},
            config,
            group_rules_map=get_group_rules_map(c),
        )
        self.assertEqual(res["group_scores"]["quiz"], Decimal("18.00"))
