from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
import math

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from courses.models import Course, Enrollment

from .models import Quiz, QuizAnswer, QuizQuestion, QuizSubmission


def _classwork_redirect(course_id):
    return redirect(f"{reverse('course_detail', args=[course_id])}?tab=classwork")


def _parse_due_date(raw_value):
    raw_value = (raw_value or "").strip()
    if not raw_value:
        return timezone.now() + timedelta(days=3)
    for fmt in (
        "%Y-%m-%dT%H:%M",
        "%d/%m/%Y %I:%M %p",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y",
    ):
        try:
            dt = datetime.strptime(raw_value, fmt)
            if fmt in ("%Y-%m-%d", "%d/%m/%Y"):
                dt = dt.replace(hour=23, minute=59)
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            return dt
        except ValueError:
            continue
    return None


@login_required
def create_quiz(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can create quizzes.")
        return redirect("course_detail", course_id=course.id)
    if course.is_archived:
        messages.error(request, "Restore this course before creating quizzes.")
        return _classwork_redirect(course.id)

    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()[:150]
        instructions = (request.POST.get("instructions") or "").strip()
        is_published = request.POST.get("is_published") == "on"

        try:
            duration = max(1, min(360, int(request.POST.get("duration_minutes") or 20)))
        except ValueError:
            duration = 20

        raw_start = (request.POST.get("start_time") or "").strip()
        raw_due = (request.POST.get("due_date") or "").strip()
        start_time = None
        if raw_start:
            start_time = _parse_due_date(raw_start)
            if start_time is None:
                messages.error(request, "Please enter a valid start date and time.")
                return redirect("quiz_create", course_id=course.id)
            if start_time < timezone.now() - timedelta(minutes=2):
                messages.error(request, "Start time cannot be in the past.")
                return redirect("quiz_create", course_id=course.id)
            due_date = start_time + timedelta(minutes=duration)
        else:
            due_date = _parse_due_date(raw_due)
            if due_date is None:
                messages.error(request, "Please enter a valid due date.")
                return redirect("quiz_create", course_id=course.id)
            if due_date <= timezone.now():
                messages.error(request, "Due date must be in the future.")
                return redirect("quiz_create", course_id=course.id)
            start_time = None

        if not title:
            messages.error(request, "Please enter a quiz title.")
            return redirect("quiz_create", course_id=course.id)

        q_types = request.POST.getlist("q_type")
        q_texts = request.POST.getlist("q_text")
        q_marks = request.POST.getlist("q_marks")
        q_options_jsons = request.POST.getlist("q_options_json")
        q_opt_a = request.POST.getlist("q_opt_a")
        q_opt_b = request.POST.getlist("q_opt_b")
        q_opt_c = request.POST.getlist("q_opt_c")
        q_opt_d = request.POST.getlist("q_opt_d")
        q_correct = request.POST.getlist("q_correct")

        questions_to_create = []
        for idx in range(len(q_texts)):
            text = (q_texts[idx] or "").strip()
            if not text:
                continue
            qtype = q_types[idx] if idx < len(q_types) and q_types[idx] in ("mcq", "written") else "mcq"
            try:
                mark_val = Decimal((q_marks[idx] if idx < len(q_marks) else "1") or "1")
            except (InvalidOperation, ValueError):
                messages.error(request, f"Invalid marks value on question '{text[:40]}'.")
                return redirect("quiz_create", course_id=course.id)
            if not mark_val.is_finite() or mark_val <= 0 or mark_val > Decimal("200"):
                messages.error(
                    request,
                    f"Marks for question '{text[:40]}' must be between 0.5 and 200.",
                )
                return redirect("quiz_create", course_id=course.id)

            if qtype == "mcq":
                options = []
                raw_json = q_options_jsons[idx] if idx < len(q_options_jsons) else ""
                if raw_json:
                    try:
                        parsed = json.loads(raw_json)
                        if isinstance(parsed, list):
                            options = [
                                str(item).strip()[:255]
                                for item in parsed
                                if str(item).strip()
                            ][:10]
                    except (ValueError, TypeError):
                        options = []
                if not options:
                    legacy_vals = [
                        (q_opt_a[idx] if idx < len(q_opt_a) else "").strip()[:255],
                        (q_opt_b[idx] if idx < len(q_opt_b) else "").strip()[:255],
                        (q_opt_c[idx] if idx < len(q_opt_c) else "").strip()[:255],
                        (q_opt_d[idx] if idx < len(q_opt_d) else "").strip()[:255],
                    ]
                    options = [v for v in legacy_vals if v]

                if len(options) < 2:
                    messages.error(
                        request,
                        f"MCQ question '{text[:40]}' needs at least 2 options.",
                    )
                    return redirect("quiz_create", course_id=course.id)

                opt_a = options[0] if len(options) > 0 else ""
                opt_b = options[1] if len(options) > 1 else ""
                opt_c = options[2] if len(options) > 2 else ""
                opt_d = options[3] if len(options) > 3 else ""
                valid_letters = [chr(65 + i) for i in range(len(options))]
                corr = (q_correct[idx] if idx < len(q_correct) else "A").strip().upper()
                if corr not in valid_letters:
                    corr = "A"
            else:
                options = []
                opt_a = opt_b = opt_c = opt_d = corr = ""

            questions_to_create.append(
                QuizQuestion(
                    question_type=qtype,
                    text=text,
                    marks=mark_val,
                    option_a=opt_a,
                    option_b=opt_b,
                    option_c=opt_c,
                    option_d=opt_d,
                    options_json=options,
                    correct_option=corr,
                    order=len(questions_to_create) + 1,
                )
            )

        if not questions_to_create:
            messages.error(request, "Add at least one question before saving the quiz.")
            return redirect("quiz_create", course_id=course.id)

        with transaction.atomic():
            quiz = Quiz.objects.create(
                course=course,
                created_by=request.user,
                title=title,
                instructions=instructions,
                duration_minutes=duration,
                start_time=start_time,
                due_date=due_date,
                is_published=is_published,
            )
            for q in questions_to_create:
                q.quiz = quiz
            QuizQuestion.objects.bulk_create(questions_to_create)
            from gradebook.grading import (
                SEMESTER_FIXED_MAX,
                calculate_semester_allocation,
                create_or_update_linked_component,
                ensure_course_grading_setup,
                get_group_rules_map,
            )

            comp = create_or_update_linked_component(quiz, "Quiz", quiz.total_marks)
            sem_alloc = calculate_semester_allocation(
                list(course.assessment_components.all()),
                ensure_course_grading_setup(course),
                get_group_rules_map(course),
            )

        max_lbl = f"{comp.max_marks.normalize():f}"
        if sem_alloc > SEMESTER_FIXED_MAX:
            messages.warning(
                request,
                f"Quiz '{quiz.title}' created and linked as '{comp.name}' ({max_lbl} marks). "
                f"Note: Semester total is now {sem_alloc:.2f} / 60 — adjust 'Counts As' or marks in the Marks tab.",
            )
        else:
            messages.success(
                request,
                f"Quiz '{quiz.title}' created ({len(questions_to_create)} question(s)) "
                f"and linked to Marks as '{comp.name}' ({max_lbl} marks).",
            )
        return _classwork_redirect(course.id)

    from gradebook.grading import ensure_course_grading_setup, next_numbered_component_name

    ensure_course_grading_setup(course)
    next_quiz_label = next_numbered_component_name(course, "Quiz")
    default_start = timezone.localtime(timezone.now() + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
    return render(
        request,
        "quiz/create_quiz.html",
        {
            "course": course,
            "default_start": default_start,
            "default_due": default_start,
            "next_quiz_label": next_quiz_label,
            "active_course_id": course.id,
            "active_nav": "courses",
        },
    )


@login_required
def take_quiz(request, quiz_id):
    quiz = get_object_or_404(
        Quiz.objects.select_related("course").prefetch_related("questions"),
        id=quiz_id,
    )
    course = quiz.course

    if request.user.role == "teacher":
        if course.teacher_id != request.user.id:
            messages.error(request, "You do not have access to this quiz.")
            return redirect("dashboard")
        return redirect("quiz_results", quiz_id=quiz.id)

    is_enrolled = Enrollment.objects.filter(course=course, student=request.user).exists()
    if not is_enrolled or not quiz.is_published:
        messages.error(request, "You do not have access to this quiz.")
        return redirect("dashboard")

    questions = list(quiz.questions.all())
    existing_sub = QuizSubmission.objects.filter(quiz=quiz, student=request.user).first()

    if request.method == "POST":
        if existing_sub:
            messages.info(request, "You have already submitted this quiz.")
            return redirect("quiz_take", quiz_id=quiz.id)
        if course.is_archived:
            messages.error(request, "This course is completed. Submissions are closed.")
            return redirect("quiz_take", quiz_id=quiz.id)
        if quiz.status == "upcoming":
            start_lbl = timezone.localtime(quiz.start_time).strftime("%d/%m/%Y %I:%M %p")
            messages.error(request, f"This quiz has not started yet. It starts at {start_lbl}.")
            return redirect("quiz_take", quiz_id=quiz.id)
        if quiz.status == "ended":
            end_lbl = timezone.localtime(quiz.end_time).strftime("%d/%m/%Y %I:%M %p")
            messages.error(request, f"Time is up! This quiz ended at {end_lbl}.")
            return redirect("quiz_take", quiz_id=quiz.id)

        mcq_score = Decimal("0.00")
        mcq_max = Decimal("0.00")
        written_max = Decimal("0.00")
        has_written = False
        answers_to_create = []

        try:
            with transaction.atomic():
                submission = QuizSubmission.objects.create(
                    quiz=quiz,
                    student=request.user,
                )
                for q in questions:
                    if q.question_type == QuizQuestion.MCQ:
                        mcq_max += q.marks
                        valid_letters = {k for k, _ in q.options_list()}
                        chosen = (request.POST.get(f"q_{q.id}") or "").strip().upper()
                        if chosen not in valid_letters:
                            chosen = ""
                        awarded = q.marks if chosen and chosen == q.correct_option else Decimal("0.00")
                        mcq_score += awarded
                        answers_to_create.append(
                            QuizAnswer(
                                submission=submission,
                                question=q,
                                selected_option=chosen,
                                marks_awarded=awarded,
                            )
                        )
                    else:
                        has_written = True
                        written_max += q.marks
                        written_txt = (request.POST.get(f"q_{q.id}") or "").strip()
                        answers_to_create.append(
                            QuizAnswer(
                                submission=submission,
                                question=q,
                                written_text=written_txt,
                                marks_awarded=None,
                            )
                        )
                QuizAnswer.objects.bulk_create(answers_to_create)
                submission.mcq_score = mcq_score
                submission.mcq_max = mcq_max
                submission.written_max = written_max
                submission.total_score = mcq_score
                submission.is_graded = not has_written
                submission.save()
                if not has_written and quiz.grade_component_id:
                    from gradebook.grading import sync_linked_mark

                    sync_linked_mark(quiz.grade_component, request.user, mcq_score)
        except IntegrityError:
            messages.info(request, "You have already submitted this quiz.")
            return redirect("quiz_take", quiz_id=quiz.id)

        messages.success(
            request,
            f"Quiz submitted! MCQ score: {mcq_score} / {mcq_max}."
            + (" Written answers are waiting for teacher review." if has_written else ""),
        )
        return redirect("quiz_take", quiz_id=quiz.id)

    answers_by_q = {}
    if existing_sub:
        answers_by_q = {a.question_id: a for a in existing_sub.answers.all()}

    question_rows = [
        {"question": q, "answer": answers_by_q.get(q.id)}
        for q in questions
    ]
    quiz_status = quiz.status
    return render(
        request,
        "quiz/take_quiz.html",
        {
            "course": course,
            "quiz": quiz,
            "quiz_status": quiz_status,
            "show_answers": quiz_status == "ended",
            "seconds_until_start": quiz.seconds_until_start,
            "seconds_remaining": quiz.seconds_remaining,
            "question_rows": question_rows,
            "submission": existing_sub,
            "total_marks": quiz.total_marks,
            "active_course_id": course.id,
            "active_nav": "courses",
        },
    )


@login_required
def quiz_results(request, quiz_id):
    quiz = get_object_or_404(
        Quiz.objects.select_related("course").prefetch_related("questions"),
        id=quiz_id,
    )
    course = quiz.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can view quiz results.")
        return redirect("dashboard")

    questions = list(quiz.questions.all())
    written_questions = [q for q in questions if q.question_type == QuizQuestion.WRITTEN]

    if request.method == "POST":
        sub_id = request.POST.get("submission_id")
        submission = get_object_or_404(QuizSubmission, id=sub_id, quiz=quiz)
        written_total = Decimal("0.00")
        invalid_fields = []
        parsed_marks = {}
        for q in written_questions:
            raw = (request.POST.get(f"mark_{q.id}") or "").strip()
            if raw == "":
                val = Decimal("0.00")
            else:
                try:
                    val = Decimal(raw)
                except (InvalidOperation, ValueError):
                    invalid_fields.append(q.text[:30])
                    continue
                if not val.is_finite() or val < Decimal("0.00") or val > q.marks:
                    invalid_fields.append(q.text[:30])
                    continue
            parsed_marks[q.id] = val
        if invalid_fields:
            messages.error(
                request,
                "Please enter valid marks within each question's max ("
                + ", ".join(invalid_fields[:3])
                + ").",
            )
            return redirect("quiz_results", quiz_id=quiz.id)

        with transaction.atomic():
            for q in written_questions:
                val = parsed_marks[q.id]
                QuizAnswer.objects.update_or_create(
                    submission=submission,
                    question=q,
                    defaults={"marks_awarded": val},
                )
                written_total += val
            submission.written_score = written_total
            submission.total_score = submission.mcq_score + written_total
            submission.is_graded = True
            submission.save(update_fields=["written_score", "total_score", "is_graded"])
            if quiz.grade_component_id:
                from gradebook.grading import sync_linked_mark

                sync_linked_mark(
                    quiz.grade_component, submission.student, submission.total_score
                )
        messages.success(request, f"Saved marks for {submission.student.display_name}.")
        return redirect("quiz_results", quiz_id=quiz.id)

    enrollments = list(
        Enrollment.objects.filter(course=course)
        .select_related("student")
        .order_by("student__student_id", "student__username")
    )
    subs_by_student = {
        s.student_id: s
        for s in QuizSubmission.objects.filter(quiz=quiz).prefetch_related("answers")
    }

    student_rows = []
    for e in enrollments:
        sub = subs_by_student.get(e.student_id)
        written_items = []
        if sub:
            ans_map = {a.question_id: a for a in sub.answers.all()}
            for q in written_questions:
                written_items.append({"question": q, "answer": ans_map.get(q.id)})
        student_rows.append(
            {"student": e.student, "submission": sub, "written_items": written_items}
        )

    return render(
        request,
        "quiz/quiz_results.html",
        {
            "course": course,
            "quiz": quiz,
            "questions": questions,
            "written_questions": written_questions,
            "student_rows": student_rows,
            "total_marks": quiz.total_marks,
            "submitted_count": len(subs_by_student),
            "active_course_id": course.id,
            "active_nav": "courses",
        },
    )


@login_required
@require_POST
def extend_quiz_time(request, quiz_id):
    quiz = get_object_or_404(Quiz.objects.select_related("course"), id=quiz_id)
    if request.user.role != "teacher" or quiz.course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can add extra quiz time.")
        return redirect("dashboard")
    if quiz.course.is_archived:
        messages.error(request, "Restore this course before changing quiz time.")
        return redirect("quiz_results", quiz_id=quiz.id)

    try:
        extra = int(request.POST.get("extra_minutes") or 0)
    except ValueError:
        extra = 0
    if extra < 1 or extra > 180:
        messages.error(request, "Enter extra time between 1 and 180 minutes.")
        return redirect("quiz_results", quiz_id=quiz.id)

    now = timezone.now()
    if quiz.start_time:
        base_end = max(quiz.end_time, now)
        new_end = base_end + timedelta(minutes=extra)
        quiz.duration_minutes = max(
            1, math.ceil((new_end - quiz.start_time).total_seconds() / 60)
        )
        quiz.due_date = quiz.end_time
        quiz.save(update_fields=["duration_minutes", "due_date"])
    else:
        base_end = max(quiz.due_date, now)
        quiz.due_date = base_end + timedelta(minutes=extra)
        quiz.duration_minutes = min(600, int(quiz.duration_minutes) + extra)
        quiz.save(update_fields=["duration_minutes", "due_date"])

    end_lbl = timezone.localtime(quiz.end_time).strftime("%d/%m/%Y %I:%M %p")
    messages.success(
        request,
        f"Added +{extra} min to '{quiz.title}'. New end time: {end_lbl}.",
    )
    return redirect("quiz_results", quiz_id=quiz.id)


@login_required
@require_POST
def toggle_quiz_publish(request, quiz_id):
    quiz = get_object_or_404(Quiz.objects.select_related("course"), id=quiz_id)
    if request.user.role != "teacher" or quiz.course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can publish quizzes.")
        return redirect("dashboard")
    if quiz.course.is_archived:
        messages.error(request, "Restore this course before changing quiz visibility.")
        return _classwork_redirect(quiz.course_id)

    quiz.is_published = not quiz.is_published
    quiz.save(update_fields=["is_published"])
    messages.success(
        request,
        f"'{quiz.title}' is now {'VISIBLE' if quiz.is_published else 'HIDDEN'} to students.",
    )
    return _classwork_redirect(quiz.course_id)


@login_required
@require_POST
def delete_quiz(request, quiz_id):
    quiz = get_object_or_404(Quiz.objects.select_related("course"), id=quiz_id)
    if request.user.role != "teacher" or quiz.course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can delete quizzes.")
        return redirect("dashboard")
    if quiz.course.is_archived:
        messages.error(request, "Restore this course before deleting quizzes.")
        return _classwork_redirect(quiz.course_id)

    title = quiz.title
    course_id = quiz.course_id
    comp_name = quiz.grade_component.name if quiz.grade_component_id else None
    from gradebook.grading import delete_linked_component

    removed_comp = delete_linked_component(quiz, has_submissions=quiz.submissions.exists())
    quiz.delete()
    if removed_comp and comp_name:
        messages.success(
            request,
            f"Deleted quiz '{title}'. '{comp_name}' was unused and freed up for the next quiz.",
        )
    elif comp_name:
        messages.success(
            request,
            f"Deleted quiz '{title}'. '{comp_name}' marks column was kept safe.",
        )
    else:
        messages.success(request, f"Deleted quiz '{title}'.")
    return _classwork_redirect(course_id)
