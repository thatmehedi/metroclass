import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from courses.models import Course, Enrollment, Submission
from notifications.models import Notification

from .forms import AssessmentComponentForm, CourseCtRuleForm
from .grading import (
    FINAL_FIXED_MAX,
    FINAL_PASS_MARK,
    GROUP_LABELS,
    SEMESTER_FIXED_MAX,
    SEMESTER_PASS_MARK,
    UGC_GRADE_SCALE,
    build_group_specs,
    build_student_transcript,
    calculate_semester_allocation,
    calculate_student_course_summary,
    detect_group_key,
    ensure_course_grading_setup,
    get_group_rules_map,
)
from .models import AssessmentComponent, AssessmentGroupRule, ComponentMark, CourseGradingConfig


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
    components = list(
        course.assessment_components.select_related("linked_quiz").all()
    )
    group_rules_map = get_group_rules_map(course)
    multi_groups, grouped_ids = build_group_specs(components, config, group_rules_map)
    groups_by_key = {g["key"]: g for g in multi_groups}
    semester_allocated = calculate_semester_allocation(components, config, group_rules_map)

    # Build ordered table columns so each group stays together with its summary
    # column immediately after its items, separated by crisp vertical dividers.
    table_columns = []
    emitted_groups = set()
    final_components = [c for c in components if c.category == AssessmentComponent.FINAL]
    for comp in components:
        if comp.category == AssessmentComponent.FINAL:
            continue
        if comp.id in grouped_ids:
            gkey = detect_group_key(comp)
            if gkey in emitted_groups:
                continue
            emitted_groups.add(gkey)
            grp = groups_by_key[gkey]
            for idx, gc in enumerate(grp["components"]):
                table_columns.append(
                    {
                        "kind": "comp",
                        "component": gc,
                        "in_group": True,
                        "group_start": idx == 0,
                        "group_end": False,
                    }
                )
            table_columns.append(
                {
                    "kind": "group",
                    "group": grp,
                    "in_group": True,
                    "group_start": False,
                    "group_end": True,
                }
            )
        else:
            table_columns.append(
                {
                    "kind": "comp",
                    "component": comp,
                    "in_group": False,
                    "group_start": True,
                    "group_end": True,
                }
            )
    for fc in final_components:
        table_columns.append(
            {
                "kind": "comp",
                "component": fc,
                "in_group": False,
                "group_start": True,
                "group_end": True,
            }
        )

    base = {
        "gb_config": config,
        "gb_ct_rule_form": CourseCtRuleForm(instance=config),
        "gb_component_form": AssessmentComponentForm(),
        "gb_components": components,
        "gb_multi_groups": multi_groups,
        "gb_table_columns": table_columns,
        "gb_policy_choices": CourseGradingConfig.CT_POLICY_CHOICES,
        "gb_existing_names": [c.name.lower() for c in components],
        "gb_has_ct": any(g["key"] == "ct" for g in multi_groups),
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
                components,
                s_marks,
                config,
                published_only=False,
                group_rules_map=group_rules_map,
            )
            table_cells = []
            for col in table_columns:
                if col["kind"] == "group":
                    grp = col["group"]
                    table_cells.append(
                        {
                            "kind": "group",
                            "group": grp,
                            "score": summary["group_scores"].get(grp["key"]),
                            "in_group": True,
                            "group_start": False,
                            "group_end": True,
                        }
                    )
                else:
                    c = col["component"]
                    table_cells.append(
                        {
                            "kind": "comp",
                            "component": c,
                            "score": s_marks.get(c.id),
                            "in_group": col["in_group"],
                            "group_start": col["group_start"],
                            "group_end": col["group_end"],
                        }
                    )
            student_rows.append(
                {
                    "student": student,
                    "table_cells": table_cells,
                    "summary": summary,
                }
            )
        base["gb_student_rows"] = student_rows
        return base

    marks_map = _get_course_marks_map(components, [user]).get(user.id, {})
    summary = calculate_student_course_summary(
        components,
        marks_map,
        config,
        published_only=True,
        group_rules_map=group_rules_map,
    )
    component_rows = [
        {
            "component": c,
            "score": marks_map.get(c.id) if c.is_published else None,
            "is_published": c.is_published,
        }
        for c in components
        if not (
            hasattr(c, "linked_quiz")
            and c.linked_quiz is not None
            and not c.linked_quiz.is_published
            and not c.is_published
        )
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

    components = list(
        course.assessment_components.select_related("linked_quiz").all()
    )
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

    if not component.is_published and component.category == AssessmentComponent.FINAL:
        config = ensure_course_grading_setup(course)
        sem_alloc = calculate_semester_allocation(
            list(course.assessment_components.all()),
            config,
            get_group_rules_map(course),
        )
        if sem_alloc != SEMESTER_FIXED_MAX:
            messages.error(
                request,
                f"Cannot publish Final Exam yet — Semester total is {sem_alloc:.2f} / 60. "
                "Make it equal 60 first.",
            )
            return _course_marks_redirect(course.id)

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
        messages.error(request, "Only this course's teacher can change CT settings.")
        return redirect("course_detail", course_id=course.id)

    config = ensure_course_grading_setup(course)
    form = CourseCtRuleForm(request.POST, instance=config)
    if form.is_valid():
        new_ct_max = form.cleaned_data["ct_max_marks"]
        existing = list(course.assessment_components.all())
        rules_map = get_group_rules_map(course)
        multi_groups, grouped_ids = build_group_specs(existing, config, rules_map)
        has_included_ct = any(g["key"] == "ct" for g in multi_groups)
        plain_total = sum(
            (
                c.max_marks
                for c in existing
                if c.category == AssessmentComponent.CONTINUOUS and c.id not in grouped_ids
            ),
            Decimal("0"),
        )
        other_groups_total = sum(
            (Decimal(g["max_marks"]) for g in multi_groups if g["key"] != "ct"),
            Decimal("0"),
        )
        non_ct_total = plain_total + other_groups_total
        if has_included_ct and non_ct_total + new_ct_max > SEMESTER_FIXED_MAX:
            messages.error(
                request,
                f"Cannot set CT to {new_ct_max:.0f} — Semester total would be "
                f"{non_ct_total + new_ct_max:.2f} / 60. Free up marks first.",
            )
            return _course_marks_redirect(course.id)
        updated = form.save()
        messages.success(
            request,
            f"CT updated: counts as {updated.ct_max_marks:.0f} ({updated.get_ct_policy_display()}).",
        )
    else:
        messages.error(request, "Please enter a valid CT weight (1–50) and rule.")
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def update_group_rule(request, course_id, group_key):
    """Update Counts As + Rule for any multi-column group (CT, Quiz, Assignment, etc.)."""
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can change group rules.")
        return redirect("course_detail", course_id=course.id)

    if group_key not in GROUP_LABELS:
        messages.error(request, "Invalid assessment group.")
        return _course_marks_redirect(course.id)

    raw_max = (request.POST.get("max_marks") or "").strip()
    policy = (request.POST.get("policy") or "").strip()
    valid_policies = {k for k, _ in CourseGradingConfig.CT_POLICY_CHOICES}
    if policy not in valid_policies:
        messages.error(request, "Invalid calculation rule selected.")
        return _course_marks_redirect(course.id)

    try:
        new_max = Decimal(raw_max)
    except (InvalidOperation, ValueError):
        messages.error(request, "Please enter a valid number for Counts As.")
        return _course_marks_redirect(course.id)

    if not new_max.is_finite() or new_max < Decimal("1") or new_max > Decimal("50"):
        messages.error(request, "Counts As must be between 1 and 50.")
        return _course_marks_redirect(course.id)

    config = ensure_course_grading_setup(course)
    components = list(
        course.assessment_components.select_related("linked_quiz").all()
    )
    rules_map = get_group_rules_map(course)
    multi_groups, grouped_ids = build_group_specs(components, config, rules_map)
    target_group = next((g for g in multi_groups if g["key"] == group_key), None)
    if target_group is None:
        messages.error(request, "Add at least 2 items of this type to configure a group rule.")
        return _course_marks_redirect(course.id)

    # Check 60-mark cap across plain items + all multi-groups
    plain_total = sum(
        (
            c.max_marks
            for c in components
            if c.category == AssessmentComponent.CONTINUOUS and c.id not in grouped_ids
        ),
        Decimal("0"),
    )
    other_groups_total = sum(
        (Decimal(g["max_marks"]) for g in multi_groups if g["key"] != group_key),
        Decimal("0"),
    )
    if plain_total + other_groups_total + new_max > SEMESTER_FIXED_MAX:
        messages.error(
            request,
            f"Cannot set {target_group['label']} to {new_max:.0f} — Semester total would be "
            f"{plain_total + other_groups_total + new_max:.2f} / 60.",
        )
        return _course_marks_redirect(course.id)

    if group_key == "ct":
        config.ct_max_marks = new_max
        config.ct_policy = policy
        config.save(update_fields=["ct_max_marks", "ct_policy"])
        policy_label = config.get_ct_policy_display()
    else:
        rule, _ = AssessmentGroupRule.objects.update_or_create(
            course=course,
            group_key=group_key,
            defaults={"max_marks": new_max, "policy": policy},
        )
        policy_label = rule.get_policy_display()

    messages.success(
        request,
        f"{target_group['label']} updated: counts as {new_max:.0f} ({policy_label}).",
    )
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def toggle_component_ct_include(request, component_id):
    component = get_object_or_404(
        AssessmentComponent.objects.select_related("course"), id=component_id
    )
    course = component.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can change CT inclusion.")
        return redirect("course_detail", course_id=course.id)
    if component.category != AssessmentComponent.CT:
        return _course_marks_redirect(course.id)

    config = ensure_course_grading_setup(course)
    existing = list(course.assessment_components.all())
    if not component.include_in_ct:
        # Turning ON — check if adding CT weight would exceed 60 (respecting group rules)
        rules_map = get_group_rules_map(course)
        multi_groups, grouped_ids = build_group_specs(existing, config, rules_map)
        already_has_ct = any(g["key"] == "ct" for g in multi_groups)
        if not already_has_ct:
            plain_total = sum(
                (
                    c.max_marks
                    for c in existing
                    if c.category == AssessmentComponent.CONTINUOUS and c.id not in grouped_ids
                ),
                Decimal("0"),
            )
            other_groups_total = sum(
                (Decimal(g["max_marks"]) for g in multi_groups if g["key"] != "ct"),
                Decimal("0"),
            )
            if plain_total + other_groups_total + config.ct_max_marks > SEMESTER_FIXED_MAX:
                messages.error(
                    request,
                    f"Cannot include '{component.name}' — Semester total would exceed 60.",
                )
                return _course_marks_redirect(course.id)

    component.include_in_ct = not component.include_in_ct
    component.save(update_fields=["include_in_ct"])
    if component.include_in_ct:
        messages.success(request, f"'{component.name}' is now included in CT.")
    else:
        messages.info(request, f"'{component.name}' is excluded from CT.")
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
        rules_map = get_group_rules_map(course)
        current_allocated = calculate_semester_allocation(existing_components, config, rules_map)

        # Simulate adding this component to see if it joins a multi-group or adds plain weight
        component.course = course
        temp_key = detect_group_key(component)
        if temp_key == "ct":
            already_has_ct = any(
                c.category == AssessmentComponent.CT and c.include_in_ct
                for c in existing_components
            )
            added_weight = Decimal("0") if already_has_ct else config.ct_max_marks
        elif temp_key is not None:
            same_count = sum(1 for c in existing_components if detect_group_key(c) == temp_key)
            # First item adds its own max_marks; 2nd+ item joins the group (0 extra marks!)
            added_weight = component.max_marks if same_count == 0 else Decimal("0")
        else:
            added_weight = component.max_marks

        if current_allocated + added_weight > SEMESTER_FIXED_MAX:
            messages.error(
                request,
                f"Cannot exceed {SEMESTER_FIXED_MAX:.0f} Semester marks "
                f"(currently {current_allocated:.2f} allocated).",
            )
            return _course_marks_redirect(course.id)

        component.course = course
        if (
            component.category == AssessmentComponent.CONTINUOUS
            and component.name.strip().lower() == "attendance"
        ):
            # Place Attendance first by default
            component.order = 0
        else:
            component.order = len(existing_components) + 1
        try:
            with transaction.atomic():
                component.save()
            # If teacher re-added Attendance, auto-sync existing attendance records.
            if (
                component.category == AssessmentComponent.CONTINUOUS
                and component.name.strip().lower() == "attendance"
            ):
                from attendance.services import sync_course_attendance_marks

                sync_course_attendance_marks(course)
            messages.success(request, f"Added '{component.name}'.")
        except IntegrityError:
            messages.error(
                request, f"An assessment named '{component.name}' already exists."
            )
    else:
        messages.error(request, "Please enter a valid assessment name and max marks.")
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
    linked_note = ""
    linked_assign = getattr(component, "linked_assignment", None)
    linked_quiz = getattr(component, "linked_quiz", None)
    if linked_assign is not None:
        linked_note = f" (unlinked from Assignment '{linked_assign.title}')"
    elif linked_quiz is not None:
        linked_note = f" (unlinked from Quiz '{linked_quiz.title}')"
    component.delete()
    messages.success(request, f"Removed '{name}'{linked_note}.")
    return _course_marks_redirect(course.id)


@login_required
@require_POST
def reorder_components(request, course_id):
    """Save teacher drag-and-drop column order for a course's assessments."""
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        return JsonResponse({"ok": False, "error": "Forbidden"}, status=403)

    try:
        payload = json.loads(request.body.decode("utf-8"))
        id_list = [int(x) for x in payload.get("order", [])]
    except (ValueError, TypeError, json.JSONDecodeError):
        return JsonResponse({"ok": False, "error": "Invalid payload"}, status=400)

    comps_by_id = {c.id: c for c in course.assessment_components.all()}
    valid_ids = [cid for cid in id_list if cid in comps_by_id]
    # Preserve any component omitted from payload at the end
    for cid in comps_by_id:
        if cid not in valid_ids:
            valid_ids.append(cid)

    to_update = []
    for idx, cid in enumerate(valid_ids, start=1):
        comp = comps_by_id[cid]
        if comp.order != idx:
            comp.order = idx
            to_update.append(comp)
    if to_update:
        with transaction.atomic():
            AssessmentComponent.objects.bulk_update(to_update, ["order"])

    return JsonResponse({"ok": True, "order": valid_ids})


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
            components = list(
        course.assessment_components.select_related("linked_quiz").all()
    )
            enrolled = [
                e.student
                for e in Enrollment.objects.filter(course=course).select_related("student")
            ]
            marks_map = _get_course_marks_map(components, enrolled)
            group_rules_map = get_group_rules_map(course)
            for student in enrolled:
                res = calculate_student_course_summary(
                    components,
                    marks_map.get(student.id, {}),
                    config,
                    published_only=False,
                    group_rules_map=group_rules_map,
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
            components = list(
        course.assessment_components.select_related("linked_quiz").all()
    )
            s_marks = _get_course_marks_map(components, [request.user]).get(
                request.user.id, {}
            )
            group_rules_map = get_group_rules_map(course)
            res = calculate_student_course_summary(
                components,
                s_marks,
                config,
                published_only=True,
                group_rules_map=group_rules_map,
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
