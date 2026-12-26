from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from courses.models import Course, Enrollment, Submission
from notifications.models import Notification

from .forms import AssessmentComponentForm, CourseCtRuleForm
from .grading import (
    FINAL_FIXED_MAX,
    FINAL_PASS_MARK,
    SEMESTER_FIXED_MAX,
    SEMESTER_PASS_MARK,
    UGC_GRADE_SCALE,
    build_student_transcript,
    calculate_semester_allocation,
    calculate_student_course_summary,
    ensure_course_grading_setup,
)
from .models import AssessmentComponent, ComponentMark


def _course_marks_redirect(course_id):
    return redirect(f"{reverse('course_detail', args=[course_id])}?tab=marks")


def _get_course_marks_map(components, students):
    """Return {student_id: {component_id: score}} in one query."""
    marks = ComponentMark.objects.filter(
        component__in=components, student__in=students
    ).values_list("student_id", "component_id", "score")
    marks_map = {}
    for student_id, component_id, score in marks:
        marks_map.setdefault(student_id, {})[component_id] = score
    return marks_map


def build_course_marks_context(course, user):
    """Build all context needed for the Marks tab inside course_detail.html."""
    config = ensure_course_grading_setup(course)
    components = list(course.assessment_components.all())
    has_ct_components = any(c.category == AssessmentComponent.CT for c in components)
    semester_allocated = calculate_semester_allocation(components, config)

    base = {
        "gb_config": config,
        "gb_ct_rule_form": CourseCtRuleForm(instance=config),
        "gb_component_form": AssessmentComponentForm(),
        "gb_components": components,
        "gb_has_ct": has_ct_components,
        "gb_published_count": sum(1 for c in components if c.is_published),
        "gb_total_components": len(components),
        "gb_semester_max": SEMESTER_FIXED_MAX,
        "gb_semester_pass": SEMESTER_PASS_MARK,
        "gb_final_max": FINAL_FIXED_MAX,
        "gb_final_pass": FINAL_PASS_MARK,
        "gb_semester_allocated": semester_allocated,
        "gb_semester_balanced": semester_allocated == SEMESTER_FIXED_MAX,
    }

    if user.role == "teacher":
        enrollments = list(
            Enrollment.objects.filter(course=course)
            .select_related("student")
            .order_by("student__student_id", "student__username")
        )
        students = [e.student for e in enrollments]
        marks_map = _get_course_marks_map(components, students)
        student_rows = []
        for student in students:
            s_marks = marks_map.get(student.id, {})
            summary = calculate_student_course_summary(
                components, s_marks, config, published_only=False
            )
            cells = [{"component": c, "score": s_marks.get(c.id)} for c in components]
            student_rows.append(
                {"student": student, "cells": cells, "summary": summary}
            )
        base["gb_student_rows"] = student_rows
        return base

    marks_map = _get_course_marks_map(components, [user]).get(user.id, {})
    summary = calculate_student_course_summary(
        components, marks_map, config, published_only=True
    )
    component_rows = [
        {
            "component": c,
            "score": marks_map.get(c.id) if c.is_published else None,
            "is_published": c.is_published,
        }
        for c in components
    ]
    base["gb_summary"] = summary
    base["gb_component_rows"] = component_rows
    return base


@login_required
def gradebook_home(request):
    if request.user.role == "student":
        return redirect("student_results")
    return redirect("analytics_dashboard")


@login_required
def student_results(request):
    """Read-only 4-year × 3-semester (1.1–4.3) transcript & CGPA page for students."""
    if request.user.role != "student":
        messages.info(
            request,
            "Manage student marks from inside each course's Marks tab.",
        )
        return redirect("my_courses")

    transcript = build_student_transcript(request.user, retake_policy="best")
    return render(
        request,
        "gradebook/results.html",
        {
            "active_nav": "results",
            "transcript": transcript,
        },
    )


@login_required
def course_marks(request, course_id):
    return _course_marks_redirect(course_id)


@login_required
@require_POST
def save_course_marks(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can update marks.")
        return redirect("course_detail", course_id=course.id)

    components = list(course.assessment_components.all())
    students = [
        e.student
        for e in Enrollment.objects.filter(course=course).select_related("student")
    ]
    errors = []
    saved = 0

    for student in students:
        for comp in components:
            field_name = f"mark_{student.id}_{comp.id}"
            if field_name not in request.POST:
                continue
            raw_value = request.POST.get(field_name, "").strip()

            if raw_value == "":
                ComponentMark.objects.filter(component=comp, student=student).delete()
                continue

            try:
                value = Decimal(raw_value)
            except (InvalidOperation, ValueError):
                errors.append(
                    f"{student.display_name} — {comp.name}: '{raw_value}' is not a valid number."
                )
                continue

            if not value.is_finite() or value < 0 or value > comp.max_marks:
                errors.append(
                    f"{student.display_name} — {comp.name}: must be between 0 and {comp.max_marks}."
                )
                continue

            ComponentMark.objects.update_or_create(
                component=comp,
                student=student,
                defaults={"score": value},
            )
            saved += 1

    if errors:
        messages.error(request, "Some marks were skipped: " + " | ".join(errors[:3]))
    else:
        messages.success(request, f"Saved {saved} mark(s) successfully.")
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def toggle_component_publish(request, component_id):
    component = get_object_or_404(
        AssessmentComponent.objects.select_related("course"), id=component_id
    )
    course = component.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can publish marks.")
        return redirect("course_detail", course_id=course.id)

    component.is_published = not component.is_published
    component.save(update_fields=["is_published"])

    if component.is_published:
        if not course.is_archived:
            link = f"{reverse('course_detail', args=[course.id])}?tab=marks"
            title = f"Marks published: {component.name} ({course.title})"
            already_notified = set(
                Notification.objects.filter(
                    notification_type=Notification.GENERAL,
                    title=title,
                    link=link,
                ).values_list("recipient_id", flat=True)
            )
            enrolled_students = [
                e.student
                for e in Enrollment.objects.filter(course=course).select_related("student")
                if e.student_id not in already_notified
            ]
            if enrolled_students:
                Notification.objects.bulk_create(
                    [
                        Notification(
                            recipient=student,
                            title=title,
                            message=(
                                f"Your teacher published '{component.name}' marks for "
                                f"{course.title}. Open the Marks tab to view your result."
                            ),
                            notification_type=Notification.GENERAL,
                            link=link,
                        )
                        for student in enrolled_students
                    ]
                )
        messages.success(request, f"'{component.name}' is now VISIBLE to students.")
    else:
        messages.info(request, f"'{component.name}' is now HIDDEN from students.")

    return _course_marks_redirect(course.id)


@login_required
@require_POST
def update_grading_config(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can change the CT rule.")
        return redirect("course_detail", course_id=course.id)

    config = ensure_course_grading_setup(course)
    form = CourseCtRuleForm(request.POST, instance=config)
    if form.is_valid():
        form.save()
        messages.success(
            request, f"CT rule updated to {config.get_ct_policy_display()}."
        )
    else:
        messages.error(request, "Invalid CT rule selected.")
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def add_component(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can add assessments.")
        return redirect("course_detail", course_id=course.id)

    config = ensure_course_grading_setup(course)
    form = AssessmentComponentForm(request.POST)
    if form.is_valid():
        component = form.save(commit=False)
        existing_components = list(course.assessment_components.all())
        current_allocated = calculate_semester_allocation(existing_components, config)
        added_weight = Decimal("0")
        if component.category == AssessmentComponent.CONTINUOUS:
            added_weight = component.max_marks
        elif component.category == AssessmentComponent.CT and not any(
            c.category == AssessmentComponent.CT for c in existing_components
        ):
            added_weight = config.ct_max_marks

        if current_allocated + added_weight > SEMESTER_FIXED_MAX:
            messages.error(
                request,
                f"Cannot exceed {SEMESTER_FIXED_MAX:.0f} Semester marks "
                f"(currently {current_allocated:.2f} allocated).",
            )
            return _course_marks_redirect(course.id)

        component.course = course
        component.order = len(existing_components) + 1
        try:
            with transaction.atomic():
                component.save()
            messages.success(request, f"Added '{component.name}'.")
        except IntegrityError:
            messages.error(
                request, f"An assessment named '{component.name}' already exists."
            )
    else:
        messages.error(request, "Please enter a valid assessment name and max marks (1–60).")
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def delete_component(request, component_id):
    component = get_object_or_404(
        AssessmentComponent.objects.select_related("course"), id=component_id
    )
    course = component.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can delete assessments.")
        return redirect("course_detail", course_id=course.id)

    if component.category == AssessmentComponent.FINAL:
        messages.error(request, "Final Exam (40 marks) is fixed and cannot be deleted.")
        return _course_marks_redirect(course.id)

    name = component.name
    component.delete()
    messages.success(request, f"Removed '{name}'.")
    return _course_marks_redirect(course.id)


@login_required
def analytics_dashboard(request):
    """Per-course submission status, marks, CGPA, and grade analytics (ORM + Chart.js)."""
    is_teacher = request.user.role == "teacher"
    grade_labels = [letter for _, letter, _ in UGC_GRADE_SCALE]
    grade_counts = {letter: 0 for letter in grade_labels}

    if is_teacher:
        base_courses = Course.objects.filter(teacher=request.user, is_archived=False)
        courses = list(
            base_courses.annotate(
                student_count=Count("enrollments", distinct=True),
                assignment_count=Count("assignments", distinct=True),
                graded_count=Count(
                    "assignments__submissions",
                    filter=Q(assignments__submissions__graded_at__isnull=False),
                    distinct=True,
                ),
                pending_count=Count(
                    "assignments__submissions",
                    filter=Q(
                        assignments__submissions__id__isnull=False,
                        assignments__submissions__graded_at__isnull=True,
                    ),
                    distinct=True,
                ),
            ).order_by("-created_at")
        )
        submissions_qs = Submission.objects.filter(
            assignment__course__teacher=request.user,
            assignment__course__is_archived=False,
        )
    else:
        base_courses = Course.objects.filter(
            enrollments__student=request.user, is_archived=False
        )
        courses = list(
            base_courses.annotate(
                assignment_count=Count("assignments", distinct=True),
                submitted_count=Count(
                    "assignments__submissions",
                    filter=Q(assignments__submissions__student=request.user),
                    distinct=True,
                ),
                graded_count=Count(
                    "assignments__submissions",
                    filter=Q(
                        assignments__submissions__student=request.user,
                        assignments__submissions__graded_at__isnull=False,
                    ),
                    distinct=True,
                ),
                pending_count=Count(
                    "assignments__submissions",
                    filter=Q(
                        assignments__submissions__student=request.user,
                        assignments__submissions__id__isnull=False,
                        assignments__submissions__graded_at__isnull=True,
                    ),
                    distinct=True,
                ),
            ).order_by("-created_at")
        )
        submissions_qs = Submission.objects.filter(
            student=request.user,
            assignment__course__enrollments__student=request.user,
            assignment__course__is_archived=False,
        )

    course_scores = {
        row["assignment__course_id"]: round(float(row["avg_score"]), 1)
        for row in submissions_qs.filter(
            graded_at__isnull=False, score__isnull=False
        )
        .values("assignment__course_id")
        .annotate(avg_score=Avg("score"))
    }
    overall_agg = submissions_qs.aggregate(
        total_graded=Count("id", filter=Q(graded_at__isnull=False)),
        total_pending=Count("id", filter=Q(graded_at__isnull=True)),
        avg_score=Avg("score", filter=Q(graded_at__isnull=False, score__isnull=False)),
    )

    total_assignments = 0
    total_missing = 0
    total_expected = 0
    total_submitted = 0
    chart_labels = []
    chart_graded = []
    chart_pending = []
    chart_missing = []

    for course in courses:
        course.avg_score = course_scores.get(course.id)
        course.submitted_total = course.graded_count + course.pending_count
        total_assignments += course.assignment_count

        if is_teacher:
            expected = course.student_count * course.assignment_count
            course.missing_count = max(expected - course.submitted_total, 0)
            course.progress_pct = (
                min(round((course.submitted_total / expected) * 100), 100)
                if expected > 0
                else 0
            )
            total_expected += expected

            config = ensure_course_grading_setup(course)
            components = list(course.assessment_components.all())
            enrolled = [
                e.student
                for e in Enrollment.objects.filter(course=course).select_related("student")
            ]
            marks_map = _get_course_marks_map(components, enrolled)
            for student in enrolled:
                res = calculate_student_course_summary(
                    components, marks_map.get(student.id, {}), config, published_only=False
                )
                if res["letter_grade"]:
                    grade_counts[res["letter_grade"]] += 1
        else:
            course.missing_count = max(
                course.assignment_count - course.submitted_count, 0
            )
            course.progress_pct = (
                min(round((course.submitted_count / course.assignment_count) * 100), 100)
                if course.assignment_count > 0
                else 0
            )
            total_expected += course.assignment_count

            config = ensure_course_grading_setup(course)
            components = list(course.assessment_components.all())
            s_marks = _get_course_marks_map(components, [request.user]).get(
                request.user.id, {}
            )
            res = calculate_student_course_summary(
                components, s_marks, config, published_only=True
            )
            course.published_pct = (
                float(res["current_pct"]) if res["current_pct"] is not None else 0
            )
            course.letter_grade = res["letter_grade"]
            course.gpa = res["gpa"]
            course.fail_reason = res["fail_reason"]

        total_submitted += course.submitted_total
        total_missing += course.missing_count
        chart_labels.append(course.title)
        chart_graded.append(course.graded_count)
        chart_pending.append(course.pending_count)
        chart_missing.append(course.missing_count)

    overall_progress_pct = (
        min(round((total_submitted / total_expected) * 100), 100)
        if total_expected > 0
        else 0
    )
    overall_avg_score = (
        round(float(overall_agg["avg_score"]), 1)
        if overall_agg["avg_score"] is not None
        else None
    )
    cgpa = (
        build_student_transcript(request.user, retake_policy="best")["cgpa"]
        if not is_teacher
        else None
    )

    chart_data = {
        "isTeacher": is_teacher,
        "labels": chart_labels,
        "graded": chart_graded,
        "pending": chart_pending,
        "missing": chart_missing,
        "totals": {
            "graded": overall_agg["total_graded"],
            "pending": overall_agg["total_pending"],
            "missing": total_missing,
        },
        "gradeLabels": grade_labels,
        "gradeValues": [grade_counts[l] for l in grade_labels],
        "studentMarksPct": (
            [c.published_pct for c in courses] if not is_teacher else []
        ),
    }

    return render(
        request,
        "gradebook/analytics.html",
        {
            "active_nav": "analytics",
            "is_teacher": is_teacher,
            "courses": courses,
            "course_count": len(courses),
            "total_assignments": total_assignments,
            "total_graded": overall_agg["total_graded"],
            "total_pending": overall_agg["total_pending"],
            "total_missing": total_missing,
            "overall_progress_pct": overall_progress_pct,
            "overall_avg_score": overall_avg_score,
            "cgpa": cgpa,
            "has_grades": any(v > 0 for v in grade_counts.values()),
            "chart_data": chart_data,
        },
    )
