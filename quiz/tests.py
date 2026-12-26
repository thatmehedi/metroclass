from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from courses.models import Assignment, Course, Enrollment, Submission
from gradebook.models import AssessmentComponent, ComponentMark

from .models import Quiz, QuizAnswer, QuizQuestion, QuizSubmission

User = get_user_model()


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class QuizFlowTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="q_teacher",
            email="q_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.other_teacher = User.objects.create_user(
            username="q_other_teacher",
            email="q_other_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.student = User.objects.create_user(
            username="q_student",
            email="q_student@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-099",
        )
        self.other_student = User.objects.create_user(
            username="q_other_student",
            email="q_other_student@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-100",
        )
        self.course = Course.objects.create(
            title="Algorithms",
            subject_code="CSE-201",
            semester="2.1",
            credits=Decimal("3.0"),
            teacher=self.teacher,
        )
        Enrollment.objects.create(course=self.course, student=self.student)

    def _create_mixed_quiz(self, is_published=True):
        due = (timezone.localtime(timezone.now()) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        self.client.force_login(self.teacher)
        post_data = {
            "title": "Quiz 1",
            "instructions": "Answer both questions.",
            "duration_minutes": "20",
            "due_date": due,
            "q_type": ["written", "mcq"],
            "q_text": ["Explain BFS.", "What is the time complexity of binary search?"],
            "q_marks": ["5", "2"],
            "q_opt_a": ["", "O(n)"],
            "q_opt_b": ["", "O(log n)"],
            "q_opt_c": ["", "O(n^2)"],
            "q_opt_d": ["", "O(1)"],
            "q_correct": ["", "B"],
        }
        if is_published:
            post_data["is_published"] = "on"
        resp = self.client.post(reverse("quiz_create", args=[self.course.id]), post_data)
        self.assertEqual(resp.status_code, 302)
        return Quiz.objects.get(course=self.course, title="Quiz 1")

    def test_teacher_creates_mixed_quiz_and_indices_align(self):
        quiz = self._create_mixed_quiz(is_published=True)
        questions = list(quiz.questions.all())
        self.assertEqual(len(questions), 2)
        self.assertEqual(questions[0].question_type, QuizQuestion.WRITTEN)
        self.assertEqual(questions[0].marks, Decimal("5.00"))
        self.assertEqual(questions[0].option_a, "")
        self.assertEqual(questions[1].question_type, QuizQuestion.MCQ)
        self.assertEqual(questions[1].option_b, "O(log n)")
        self.assertEqual(questions[1].correct_option, "B")
        self.assertEqual(quiz.total_marks, Decimal("7.00"))

        resp = self.client.get(reverse("course_detail", args=[self.course.id]) + "?tab=classwork")
        self.assertContains(resp, "+ Create Quiz")
        self.assertContains(resp, "Quiz 1")

    def test_student_submits_quiz_and_teacher_grades_written(self):
        quiz = self._create_mixed_quiz(is_published=True)
        written_q = quiz.questions.get(question_type=QuizQuestion.WRITTEN)
        mcq_q = quiz.questions.get(question_type=QuizQuestion.MCQ)

        self.client.force_login(self.student)
        # Student sees quiz in classwork
        cw = self.client.get(reverse("course_detail", args=[self.course.id]) + "?tab=classwork")
        self.assertContains(cw, "Quiz 1")
        self.assertContains(cw, "Start Quiz")

        resp = self.client.post(
            reverse("quiz_take", args=[quiz.id]),
            {
                f"q_{mcq_q.id}": "B",
                f"q_{written_q.id}": "BFS uses a queue to explore level by level.",
            },
        )
        self.assertEqual(resp.status_code, 302)
        sub = QuizSubmission.objects.get(quiz=quiz, student=self.student)
        self.assertEqual(sub.mcq_score, Decimal("2.00"))
        self.assertEqual(sub.mcq_max, Decimal("2.00"))
        self.assertEqual(sub.written_max, Decimal("5.00"))
        self.assertFalse(sub.is_graded)

        # Double-submit does not change existing submission
        self.client.post(
            reverse("quiz_take", args=[quiz.id]),
            {f"q_{mcq_q.id}": "A", f"q_{written_q.id}": "Changed"},
        )
        sub.refresh_from_db()
        self.assertEqual(sub.mcq_score, Decimal("2.00"))
        self.assertEqual(
            QuizAnswer.objects.get(submission=sub, question=written_q).written_text,
            "BFS uses a queue to explore level by level.",
        )

        # Teacher grades written question
        self.client.force_login(self.teacher)
        grade_resp = self.client.post(
            reverse("quiz_results", args=[quiz.id]),
            {"submission_id": str(sub.id), f"mark_{written_q.id}": "4.5"},
        )
        self.assertEqual(grade_resp.status_code, 302)
        sub.refresh_from_db()
        self.assertTrue(sub.is_graded)
        self.assertEqual(sub.written_score, Decimal("4.50"))
        self.assertEqual(sub.total_score, Decimal("6.50"))

        # Student sees graded score in review page
        self.client.force_login(self.student)
        review = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(review, "6.50 / 7")

    def test_draft_visibility_and_permissions(self):
        quiz = self._create_mixed_quiz(is_published=False)

        # Clear teacher's creation flash message before logging in as student
        self.client.get(reverse("course_detail", args=[self.course.id]) + "?tab=classwork")

        # Enrolled student cannot open draft quiz or see it in classwork
        self.client.force_login(self.student)
        cw = self.client.get(reverse("course_detail", args=[self.course.id]) + "?tab=classwork")
        self.assertEqual(cw.context["quizzes"], [])
        self.assertNotContains(cw, "Quiz 1")
        resp = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertEqual(resp.status_code, 302)

        # Non-enrolled student cannot access even after publish
        self.client.force_login(self.teacher)
        self.client.post(reverse("quiz_toggle_publish", args=[quiz.id]))
        quiz.refresh_from_db()
        self.assertTrue(quiz.is_published)

        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(reverse("quiz_take", args=[quiz.id])).status_code, 302)

        # Other teacher cannot create, view results, toggle publish, or delete
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(reverse("quiz_create", args=[self.course.id])).status_code, 302)
        self.assertEqual(self.client.get(reverse("quiz_results", args=[quiz.id])).status_code, 302)
        self.client.post(reverse("quiz_toggle_publish", args=[quiz.id]))
        quiz.refresh_from_db()
        self.assertTrue(quiz.is_published)
        self.client.post(reverse("quiz_delete", args=[quiz.id]))
        self.assertTrue(Quiz.objects.filter(id=quiz.id).exists())

    def test_archived_course_blocks_quiz_changes_and_submissions(self):
        quiz = self._create_mixed_quiz(is_published=True)
        self.course.is_archived = True
        self.course.save(update_fields=["is_archived"])

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("quiz_create", args=[self.course.id])).status_code, 302)
        self.client.post(reverse("quiz_delete", args=[quiz.id]))
        self.assertTrue(Quiz.objects.filter(id=quiz.id).exists())

        self.client.force_login(self.student)
        mcq_q = quiz.questions.get(question_type=QuizQuestion.MCQ)
        self.client.post(reverse("quiz_take", args=[quiz.id]), {f"q_{mcq_q.id}": "B"})
        self.assertFalse(QuizSubmission.objects.filter(quiz=quiz, student=self.student).exists())


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ClassworkGradebookLinkTests(TestCase):
    def setUp(self):
        self.teacher = User.objects.create_user(
            username="lk_teacher",
            email="lk_teacher@example.com",
            password="Password123!",
            role="teacher",
        )
        self.student = User.objects.create_user(
            username="lk_student",
            email="lk_student@example.com",
            password="Password123!",
            role="student",
            student_id="232-115-201",
        )
        self.course = Course.objects.create(
            title="Data Structures",
            subject_code="CSE-203",
            semester="1.2",
            credits=Decimal("3.0"),
            teacher=self.teacher,
        )
        Enrollment.objects.create(course=self.course, student=self.student)

    def _future_due(self, days=3):
        return (timezone.localtime(timezone.now()) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M")

    def test_assignments_auto_link_sync_edit_and_delete(self):
        self.client.force_login(self.teacher)
        # Create Assignment 1 (15 marks) and Assignment 2 (20 marks)
        self.client.post(
            reverse("create_assignment", args=[self.course.id]),
            {
                "title": "Linked List Lab",
                "max_marks": "15",
                "instructions": "Implement singly linked list.",
                "due_date": self._future_due(2),
            },
        )
        self.client.post(
            reverse("create_assignment", args=[self.course.id]),
            {
                "title": "Stack & Queue",
                "max_marks": "20",
                "instructions": "Implement stack and queue.",
                "due_date": self._future_due(5),
            },
        )
        a1 = Assignment.objects.get(course=self.course, title="Linked List Lab")
        a2 = Assignment.objects.get(course=self.course, title="Stack & Queue")
        self.assertIsNotNone(a1.grade_component)
        self.assertIsNotNone(a2.grade_component)
        self.assertEqual(a1.grade_component.name, "Assignment 1")
        self.assertEqual(a1.grade_component.max_marks, Decimal("15.00"))
        self.assertEqual(a2.grade_component.name, "Assignment 2")
        self.assertEqual(a2.grade_component.max_marks, Decimal("20.00"))

        # Student submits Assignment 1
        sub = Submission.objects.create(
            assignment=a1,
            student=self.student,
            file=SimpleUploadedFile("work.txt", b"hello"),
        )

        # Reject score above max_marks (16 > 15)
        bad_resp = self.client.post(
            reverse("grade_submission", args=[sub.id]),
            {"score": "16", "feedback": "Too high"},
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertFalse(ComponentMark.objects.filter(component=a1.grade_component, student=self.student).exists())

        # Valid score (12) syncs to linked Marks column
        ok_resp = self.client.post(
            reverse("grade_submission", args=[sub.id]),
            {"score": "12", "feedback": "Good job!"},
        )
        self.assertEqual(ok_resp.status_code, 302)
        mark = ComponentMark.objects.get(component=a1.grade_component, student=self.student)
        self.assertEqual(mark.score, Decimal("12.00"))

        # Editing Assignment 1 max_marks updates linked column
        self.client.post(
            reverse("edit_assignment", args=[a1.id]),
            {
                "title": "Linked List Lab",
                "max_marks": "10",
                "instructions": "Updated.",
                "due_date": self._future_due(4),
            },
        )
        a1.grade_component.refresh_from_db()
        self.assertEqual(a1.grade_component.max_marks, Decimal("10.00"))

        # Deleting unused Assignment 2 frees 'Assignment 2' so the next one reuses it
        a2_comp_id = a2.grade_component_id
        self.client.post(reverse("delete_assignment", args=[a2.id]))
        self.assertFalse(AssessmentComponent.objects.filter(id=a2_comp_id).exists())
        create_page = self.client.get(reverse("create_assignment", args=[self.course.id]))
        self.assertContains(create_page, "Marks: Assignment 2")
        self.client.post(
            reverse("create_assignment", args=[self.course.id]),
            {
                "title": "Stack & Queue Retry",
                "max_marks": "10",
                "instructions": "Redo.",
                "due_date": self._future_due(6),
            },
        )
        a2_retry = Assignment.objects.get(course=self.course, title="Stack & Queue Retry")
        self.assertEqual(a2_retry.grade_component.name, "Assignment 2")

        # Deleting graded Assignment 1 keeps its 'Assignment 1' marks column safe
        a1_comp_id = a1.grade_component_id
        self.client.post(reverse("delete_assignment", args=[a1.id]))
        self.assertTrue(AssessmentComponent.objects.filter(id=a1_comp_id).exists())

    def test_quizzes_auto_link_and_sync_marks(self):
        self.client.force_login(self.teacher)
        # Quiz 1: MCQ-only (10 marks)
        self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Quiz One",
                "duration_minutes": "10",
                "due_date": self._future_due(2),
                "is_published": "on",
                "q_type": ["mcq", "mcq"],
                "q_text": ["Q1?", "Q2?"],
                "q_marks": ["5", "5"],
                "q_opt_a": ["1", "2"],
                "q_opt_b": ["3", "4"],
                "q_opt_c": ["5", "6"],
                "q_opt_d": ["7", "8"],
                "q_correct": ["A", "B"],
            },
        )
        # Quiz 2: Mixed (2 MCQ + 5 Written = 7 marks)
        self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Quiz Two",
                "duration_minutes": "15",
                "due_date": self._future_due(4),
                "is_published": "on",
                "q_type": ["mcq", "written"],
                "q_text": ["MCQ Q?", "Written Q?"],
                "q_marks": ["2", "5"],
                "q_opt_a": ["X", ""],
                "q_opt_b": ["Y", ""],
                "q_opt_c": ["Z", ""],
                "q_opt_d": ["W", ""],
                "q_correct": ["A", ""],
            },
        )
        q1 = Quiz.objects.get(course=self.course, title="Quiz One")
        q2 = Quiz.objects.get(course=self.course, title="Quiz Two")
        self.assertEqual(q1.grade_component.name, "Quiz 1")
        self.assertEqual(q1.grade_component.max_marks, Decimal("10.00"))
        self.assertEqual(q2.grade_component.name, "Quiz 2")
        self.assertEqual(q2.grade_component.max_marks, Decimal("7.00"))

        # Student submits MCQ-only Quiz 1 -> syncs immediately (5/10)
        self.client.force_login(self.student)
        q1_qs = list(q1.questions.all())
        self.client.post(
            reverse("quiz_take", args=[q1.id]),
            {f"q_{q1_qs[0].id}": "A", f"q_{q1_qs[1].id}": "C"},
        )
        m1 = ComponentMark.objects.get(component=q1.grade_component, student=self.student)
        self.assertEqual(m1.score, Decimal("5.00"))

        # Student submits mixed Quiz 2 -> waits for teacher grading before syncing
        q2_mcq = q2.questions.get(question_type=QuizQuestion.MCQ)
        q2_wr = q2.questions.get(question_type=QuizQuestion.WRITTEN)
        self.client.post(
            reverse("quiz_take", args=[q2.id]),
            {f"q_{q2_mcq.id}": "A", f"q_{q2_wr.id}": "My answer"},
        )
        self.assertFalse(ComponentMark.objects.filter(component=q2.grade_component, student=self.student).exists())

        # Teacher grades Quiz 2 written answer -> syncs total (2 + 4 = 6.00)
        sub2 = QuizSubmission.objects.get(quiz=q2, student=self.student)
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("quiz_results", args=[q2.id]),
            {"submission_id": str(sub2.id), f"mark_{q2_wr.id}": "4"},
        )
        m2 = ComponentMark.objects.get(component=q2.grade_component, student=self.student)
        self.assertEqual(m2.score, Decimal("6.00"))

        # Deleting graded Quiz 2 keeps its 'Quiz 2' marks column safe
        q2_comp_id = q2.grade_component_id
        self.client.post(reverse("quiz_delete", args=[q2.id]))
        self.assertTrue(AssessmentComponent.objects.filter(id=q2_comp_id).exists())

        # Create Quiz 3 (unused) -> delete -> next quiz reuses 'Quiz 3'
        quiz_page = self.client.get(reverse("quiz_create", args=[self.course.id]))
        self.assertContains(quiz_page, "Marks: Quiz 3")
        self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Draft Quiz 3",
                "duration_minutes": "10",
                "due_date": self._future_due(5),
                "q_type": ["mcq"],
                "q_text": ["Unused?"],
                "q_marks": ["5"],
                "q_opt_a": ["Yes"],
                "q_opt_b": ["No"],
                "q_opt_c": ["Maybe"],
                "q_opt_d": ["None"],
                "q_correct": ["A"],
            },
        )
        q3 = Quiz.objects.get(course=self.course, title="Draft Quiz 3")
        self.assertEqual(q3.grade_component.name, "Quiz 3")
        q3_comp_id = q3.grade_component_id
        self.client.post(reverse("quiz_delete", args=[q3.id]))
        self.assertFalse(AssessmentComponent.objects.filter(id=q3_comp_id).exists())
        quiz_page_after = self.client.get(reverse("quiz_create", args=[self.course.id]))
        self.assertContains(quiz_page_after, "Marks: Quiz 3")

    def test_flexible_mcq_options_two_and_six(self):
        import json

        self.client.force_login(self.teacher)
        resp = self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Flex Quiz",
                "duration_minutes": "10",
                "due_date": self._future_due(3),
                "is_published": "on",
                "q_type": ["mcq", "mcq"],
                "q_text": ["Is Python interpreted?", "Pick letter F"],
                "q_marks": ["2", "3"],
                "q_options_json": [
                    json.dumps(["True", "False"]),
                    json.dumps(["One", "Two", "Three", "Four", "Five", "Six"]),
                ],
                "q_correct": ["A", "F"],
            },
        )
        self.assertEqual(resp.status_code, 302)
        quiz = Quiz.objects.get(course=self.course, title="Flex Quiz")
        qs = list(quiz.questions.all())
        self.assertEqual(len(qs[0].options_list()), 2)
        self.assertEqual(len(qs[1].options_list()), 6)
        self.assertEqual(qs[1].options_list()[5], ("F", "Six"))

        self.client.force_login(self.student)
        take_page = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(take_page, "Six")
        self.client.post(
            reverse("quiz_take", args=[quiz.id]),
            {f"q_{qs[0].id}": "A", f"q_{qs[1].id}": "F"},
        )
        sub = QuizSubmission.objects.get(quiz=quiz, student=self.student)
        self.assertEqual(sub.mcq_score, Decimal("5.00"))
        self.assertTrue(sub.is_graded)

    def test_past_due_date_rejected_on_quiz(self):
        import json

        past_due = (timezone.localtime(timezone.now()) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        self.client.force_login(self.teacher)
        resp = self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Past Quiz",
                "duration_minutes": "10",
                "due_date": past_due,
                "q_type": ["mcq"],
                "q_text": ["Q?"],
                "q_marks": ["2"],
                "q_options_json": [json.dumps(["Yes", "No"])],
                "q_correct": ["A"],
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(Quiz.objects.filter(course=self.course, title="Past Quiz").exists())

    def test_scheduled_window_blocks_early_and_late_and_extend_reopens(self):
        import json

        # Create upcoming quiz (starts in 10 min, 20 min duration)
        start = (timezone.localtime(timezone.now()) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
        self.client.force_login(self.teacher)
        resp = self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Timed Quiz",
                "duration_minutes": "20",
                "start_time": start,
                "is_published": "on",
                "q_type": ["mcq"],
                "q_text": ["2 + 2 = ?"],
                "q_marks": ["5"],
                "q_options_json": [json.dumps(["3", "4"])],
                "q_correct": ["B"],
            },
        )
        self.assertEqual(resp.status_code, 302)
        quiz = Quiz.objects.get(course=self.course, title="Timed Quiz")
        self.assertEqual(quiz.status, "upcoming")
        self.assertEqual(quiz.duration_minutes, 20)
        q1 = quiz.questions.first()

        # Student CANNOT submit before start_time
        self.client.force_login(self.student)
        self.client.post(reverse("quiz_take", args=[quiz.id]), {f"q_{q1.id}": "B"})
        self.assertFalse(QuizSubmission.objects.filter(quiz=quiz, student=self.student).exists())
        wait_page = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(wait_page, "NOT STARTED YET")

        # Move quiz to ENDED (started 30 min ago, 20 min duration -> ended 10 min ago)
        quiz.start_time = timezone.now() - timedelta(minutes=30)
        quiz.due_date = quiz.end_time
        quiz.save(update_fields=["start_time", "due_date"])
        self.assertEqual(quiz.status, "ended")

        # Student CANNOT submit after end_time
        self.client.post(reverse("quiz_take", args=[quiz.id]), {f"q_{q1.id}": "B"})
        self.assertFalse(QuizSubmission.objects.filter(quiz=quiz, student=self.student).exists())
        ended_page = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(ended_page, "Time is up")

        # Student CANNOT extend time
        self.client.post(reverse("quiz_extend_time", args=[quiz.id]), {"extra_minutes": "10"})
        quiz.refresh_from_db()
        self.assertEqual(quiz.status, "ended")

        # Teacher adds +10 min -> quiz RE-OPENS live!
        self.client.force_login(self.teacher)
        self.client.post(reverse("quiz_extend_time", args=[quiz.id]), {"extra_minutes": "10"})
        quiz.refresh_from_db()
        self.assertEqual(quiz.status, "live")
        self.assertGreater(quiz.seconds_remaining, 500)

        # Student submits while live -> score visible, green "Correct" answer HIDDEN until end_time
        self.client.force_login(self.student)
        self.client.post(reverse("quiz_take", args=[quiz.id]), {f"q_{q1.id}": "B"})
        sub = QuizSubmission.objects.get(quiz=quiz, student=self.student)
        self.assertEqual(sub.mcq_score, Decimal("5.00"))
        live_review = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(live_review, "5 / 5")
        self.assertContains(live_review, "Correct answers will be visible after the quiz ends")
        self.assertNotContains(live_review, "is-correct")

        # Once quiz ends, green "Correct" answers appear
        quiz.start_time = timezone.now() - timedelta(minutes=120)
        quiz.due_date = quiz.end_time
        quiz.save(update_fields=["start_time", "due_date"])
        ended_review = self.client.get(reverse("quiz_take", args=[quiz.id]))
        self.assertContains(ended_review, "is-correct")

    def test_bug_fixes_validation_archive_publish_and_large_quiz_marks(self):
        import json

        # 1. Invalid negative question mark rejected
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Bad Mark Quiz",
                "duration_minutes": "15",
                "start_time": (timezone.localtime(timezone.now()) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
                "is_published": "on",
                "q_type": ["mcq"],
                "q_text": ["Bad?"],
                "q_marks": ["-5"],
                "q_options_json": [json.dumps(["A", "B"])],
                "q_correct": ["A"],
            },
        )
        self.assertFalse(Quiz.objects.filter(course=self.course, title="Bad Mark Quiz").exists())

        # 2. Quiz totaling 100 marks stays 100.00 in Marks (no silent clamp to 60)
        self.client.post(
            reverse("quiz_create", args=[self.course.id]),
            {
                "title": "Big Quiz 100",
                "duration_minutes": "30",
                "start_time": (timezone.localtime(timezone.now()) - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M"),
                "is_published": "on",
                "q_type": ["mcq", "written"],
                "q_text": ["Big MCQ", "Big Written"],
                "q_marks": ["50", "50"],
                "q_options_json": [json.dumps(["Right", "Wrong"]), "[]"],
                "q_correct": ["A", ""],
            },
        )
        big_quiz = Quiz.objects.get(course=self.course, title="Big Quiz 100")
        self.assertEqual(big_quiz.grade_component.max_marks, Decimal("100.00"))

        # 3. Student submits -> teacher enters invalid 'abc' written mark -> rejected, not turned into 0
        q_mcq = big_quiz.questions.get(question_type=QuizQuestion.MCQ)
        q_wr = big_quiz.questions.get(question_type=QuizQuestion.WRITTEN)
        self.client.force_login(self.student)
        self.client.post(reverse("quiz_take", args=[big_quiz.id]), {f"q_{q_mcq.id}": "A", f"q_{q_wr.id}": "Ans"})
        sub = QuizSubmission.objects.get(quiz=big_quiz, student=self.student)

        self.client.force_login(self.teacher)
        self.client.post(reverse("quiz_results", args=[big_quiz.id]), {"submission_id": str(sub.id), f"mark_{q_wr.id}": "40"})
        sub.refresh_from_db()
        self.assertEqual(sub.written_score, Decimal("40.00"))
        self.assertEqual(sub.total_score, Decimal("90.00"))

        # Now send invalid 'abc' -> score MUST remain 40.00 (not overwritten with 0)
        self.client.post(reverse("quiz_results", args=[big_quiz.id]), {"submission_id": str(sub.id), f"mark_{q_wr.id}": "abc"})
        sub.refresh_from_db()
        self.assertEqual(sub.written_score, Decimal("40.00"))

        # 4. Archived course blocks toggle_quiz_publish
        self.course.is_archived = True
        self.course.save(update_fields=["is_archived"])
        self.client.post(reverse("quiz_toggle_publish", args=[big_quiz.id]))
        big_quiz.refresh_from_db()
        self.assertTrue(big_quiz.is_published)
