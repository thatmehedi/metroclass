from decimal import Decimal, ROUND_HALF_UP

from .models import AssessmentComponent, CourseGradingConfig

# Fixed university semester structure: 60 (continuous) + 40 (final) = 100 marks.
SEMESTER_FIXED_MAX = Decimal("60.00")
FINAL_FIXED_MAX = Decimal("40.00")
SEMESTER_PASS_MARK = Decimal("24.00")
FINAL_PASS_MARK = Decimal("16.00")

# Bangladesh UGC standard 4.00 grading scale.
UGC_GRADE_SCALE = [
    (Decimal("80"), "A+", Decimal("4.00")),
    (Decimal("75"), "A", Decimal("3.75")),
    (Decimal("70"), "A-", Decimal("3.50")),
    (Decimal("65"), "B+", Decimal("3.25")),
    (Decimal("60"), "B", Decimal("3.00")),
    (Decimal("55"), "B-", Decimal("2.75")),
    (Decimal("50"), "C+", Decimal("2.50")),
    (Decimal("45"), "C", Decimal("2.25")),
    (Decimal("40"), "D", Decimal("2.00")),
    (Decimal("0"), "F", Decimal("0.00")),
]

DEFAULT_COMPONENTS = [
    ("Attendance", AssessmentComponent.CONTINUOUS, Decimal("10.00"), 1),
    ("Viva", AssessmentComponent.CONTINUOUS, Decimal("10.00"), 2),
    ("Assignment", AssessmentComponent.CONTINUOUS, Decimal("10.00"), 3),
    ("CT 1", AssessmentComponent.CT, Decimal("20.00"), 4),
    ("CT 2", AssessmentComponent.CT, Decimal("20.00"), 5),
    ("CT 3", AssessmentComponent.CT, Decimal("20.00"), 6),
    ("Project", AssessmentComponent.CONTINUOUS, Decimal("10.00"), 7),
    ("Final Exam", AssessmentComponent.FINAL, FINAL_FIXED_MAX, 8),
]


def _q2(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def ensure_course_grading_setup(course):
    """Ensure a course has a grading config and default 60+40 components once."""
    config, _ = CourseGradingConfig.objects.get_or_create(course=course)
    if not course.assessment_components.exists():
        AssessmentComponent.objects.bulk_create(
            [
                AssessmentComponent(
                    course=course,
                    name=name,
                    category=category,
                    max_marks=max_marks,
                    order=order,
                    is_published=False,
                )
                for name, category, max_marks, order in DEFAULT_COMPONENTS
            ]
        )
    else:
        # Ensure a fixed 40-mark Final Exam column always exists.
        if not course.assessment_components.filter(
            category=AssessmentComponent.FINAL
        ).exists():
            AssessmentComponent.objects.create(
                course=course,
                name="Final Exam",
                category=AssessmentComponent.FINAL,
                max_marks=FINAL_FIXED_MAX,
                order=99,
                is_published=False,
            )
    return config


def get_ugc_grade(percentage):
    """Return (letter_grade, gpa) for a percentage on the Bangladesh UGC 4.00 scale."""
    pct = Decimal(percentage)
    for threshold, letter, gpa in UGC_GRADE_SCALE:
        if pct >= threshold:
            return letter, gpa
    return "F", Decimal("0.00")


def calculate_ct_score(ct_pairs, policy, ct_max_marks):
    """Compute effective CT score normalized to ct_max_marks."""
    normalized = []
    for score, max_marks in ct_pairs:
        if score is None or not max_marks or max_marks <= 0:
            continue
        normalized.append((Decimal(score) / Decimal(max_marks)) * Decimal(ct_max_marks))

    if not normalized:
        return None

    normalized.sort(reverse=True)
    if policy == CourseGradingConfig.BEST_1:
        return _q2(normalized[0])
    if policy == CourseGradingConfig.BEST_2_AVG:
        top = normalized[:2]
        return _q2(sum(top) / Decimal(len(top)))
    return _q2(sum(normalized) / Decimal(len(normalized)))


def calculate_semester_allocation(components, config):
    """Return total allocated marks inside the fixed 60-mark Semester section."""
    non_ct = sum(
        (c.max_marks for c in components if c.category == AssessmentComponent.CONTINUOUS),
        Decimal("0"),
    )
    has_ct = any(c.category == AssessmentComponent.CT for c in components)
    ct_weight = config.ct_max_marks if has_ct else Decimal("0")
    return _q2(non_ct + ct_weight)


def calculate_student_course_summary(
    components, marks_by_component_id, config, published_only=False
):
    """Calculate marks breakdown with fixed 60 (pass >=24) + 40 (pass >=16) = 100.

    If a student fails either Semester (<24/60) or Final (<16/40), grade is F (0.00).
    """
    active_components = [
        c for c in components if (not published_only or c.is_published)
    ]
    continuous_components = [
        c for c in active_components if c.category == AssessmentComponent.CONTINUOUS
    ]
    ct_components = [
        c for c in active_components if c.category == AssessmentComponent.CT
    ]
    final_components = [
        c for c in active_components if c.category == AssessmentComponent.FINAL
    ]

    # Non-CT continuous marks (teacher chooses freely inside 60)
    non_ct_possible = sum((c.max_marks for c in continuous_components), Decimal("0"))
    non_ct_earned = Decimal("0")
    non_ct_has_mark = False
    for comp in continuous_components:
        mark = marks_by_component_id.get(comp.id)
        if mark is not None:
            non_ct_earned += Decimal(mark)
            non_ct_has_mark = True

    # CT score calculated using policy (Best 1 / Best 2 Avg / All Avg)
    ct_pairs = []
    for comp in ct_components:
        mark = marks_by_component_id.get(comp.id)
        if mark is not None:
            ct_pairs.append((mark, comp.max_marks))
    ct_score = calculate_ct_score(ct_pairs, config.ct_policy, config.ct_max_marks)
    ct_possible = config.ct_max_marks if ct_components else Decimal("0")

    continuous_possible = non_ct_possible + ct_possible
    continuous_earned = non_ct_earned + (ct_score or Decimal("0"))
    has_continuous = non_ct_has_mark or (ct_score is not None)

    # Final Exam (fixed 40 marks, pass >= 16)
    final_possible = FINAL_FIXED_MAX if final_components else Decimal("0")
    final_earned = Decimal("0")
    has_final = False
    for comp in final_components:
        mark = marks_by_component_id.get(comp.id)
        if mark is not None:
            final_earned += Decimal(mark)
            has_final = True

    total_earned = continuous_earned + final_earned
    semester_allocated = calculate_semester_allocation(components, config)

    # Pass/fail checks on the fixed 60 + 40 structure.
    passed_semester = (
        continuous_earned >= SEMESTER_PASS_MARK if has_continuous else None
    )
    passed_final = final_earned >= FINAL_PASS_MARK if has_final else None

    percentage = None
    letter_grade = None
    gpa = None
    is_final_ready = False
    fail_reason = None

    if has_final:
        is_final_ready = True
        percentage = _q2(total_earned)  # Out of fixed 100
        if has_continuous and continuous_earned < SEMESTER_PASS_MARK:
            letter_grade, gpa = "F", Decimal("0.00")
            fail_reason = "Failed Semester (<24/60)"
        elif final_earned < FINAL_PASS_MARK:
            letter_grade, gpa = "F", Decimal("0.00")
            fail_reason = "Failed Final (<16/40)"
        elif not has_continuous:
            letter_grade, gpa = "F", Decimal("0.00")
            fail_reason = "Missing Semester Marks (<24/60)"
        else:
            letter_grade, gpa = get_ugc_grade(percentage)

    current_pct = (
        _q2((total_earned / (continuous_possible + final_possible)) * Decimal("100"))
        if (continuous_possible + final_possible) > 0 and (has_continuous or has_final)
        else None
    )

    return {
        "ct_score": ct_score,
        "ct_possible": _q2(ct_possible),
        "continuous_earned": _q2(continuous_earned) if has_continuous else None,
        "continuous_possible": _q2(continuous_possible),
        "semester_fixed_max": SEMESTER_FIXED_MAX,
        "semester_pass_mark": SEMESTER_PASS_MARK,
        "semester_allocated": semester_allocated,
        "passed_semester": passed_semester,
        "final_earned": _q2(final_earned) if has_final else None,
        "final_possible": FINAL_FIXED_MAX,
        "final_pass_mark": FINAL_PASS_MARK,
        "passed_final": passed_final,
        "total_earned": _q2(total_earned) if (has_continuous or has_final) else None,
        "total_possible": _q2(continuous_possible + final_possible),
        "course_full_possible": _q2(SEMESTER_FIXED_MAX + FINAL_FIXED_MAX),
        "current_pct": current_pct,
        "percentage": percentage,
        "letter_grade": letter_grade,
        "gpa": gpa,
        "is_final_ready": is_final_ready,
        "fail_reason": fail_reason,
    }


def calculate_cgpa(course_results):
    """Return credit-weighted CGPA across official completed courses."""
    weighted_sum = Decimal("0")
    total_credits = Decimal("0")
    for item in course_results:
        if item.get("gpa") is not None and item.get("credits"):
            credits = Decimal(item["credits"])
            weighted_sum += Decimal(item["gpa"]) * credits
            total_credits += credits
    if total_credits <= 0:
        return None
    return _q2(weighted_sum / total_credits)


def build_student_transcript(student, retake_policy="best"):
    """Build a read-only 4-year × 3-semester (1.1–4.3) transcript for a student.

    Includes both active and archived courses, strictly using published marks only.
    Courses with the same normalized subject_code are linked as retakes across
    different teachers, batches (groups), and semesters.
    """
    from courses.models import Course, Enrollment
    from .models import ComponentMark

    semester_labels = dict(Course.SEMESTER_CHOICES)
    semester_order = [code for code, _ in Course.SEMESTER_CHOICES]
    order_index = {code: idx for idx, code in enumerate(semester_order)}

    enrollments_by_course = {
        e.course_id: e
        for e in Enrollment.objects.filter(student=student).select_related(
            "course", "course__teacher", "course__group"
        )
    }
    courses = list(
        Course.objects.filter(id__in=enrollments_by_course.keys())
        .select_related("teacher", "group")
        .prefetch_related("assessment_components")
        .distinct()
    )
    if not courses:
        return {
            "semesters": [],
            "years": [1, 2, 3, 4],
            "cgpa": None,
            "completed_credits": Decimal("0.0"),
            "attempted_credits": Decimal("0.0"),
            "unique_completed_count": 0,
            "total_courses": 0,
            "retakes_replaced": 0,
            "latest_semester": None,
            "latest_sgpa": None,
            "retake_policy": retake_policy,
        }

    # Fetch published marks for all enrolled courses in one query
    marks_rows = ComponentMark.objects.filter(
        component__course__in=courses,
        component__is_published=True,
        student=student,
    ).values_list("component__course_id", "component_id", "score")
    marks_by_course = {}
    for course_id, comp_id, score in marks_rows:
        marks_by_course.setdefault(course_id, {})[comp_id] = score

    def _effective_sem(c):
        enr = enrollments_by_course.get(c.id)
        return (enr.retake_semester if enr and enr.retake_semester else c.semester) or ""

    # Chronological order: 1.1..4.3, then unassigned legacy courses
    courses.sort(
        key=lambda c: (
            order_index.get(_effective_sem(c), 999),
            c.created_at,
            c.id,
        )
    )

    entries = []
    completed_by_key = {}
    for course in courses:
        config = ensure_course_grading_setup(course)
        components = list(course.assessment_components.all())
        s_marks = marks_by_course.get(course.id, {})
        summary = calculate_student_course_summary(
            components, s_marks, config, published_only=True
        )
        norm_code = (course.subject_code or "").strip().upper()
        match_key = f"code:{norm_code}" if norm_code else f"course:{course.id}"
        enr = enrollments_by_course.get(course.id)
        sem_code = _effective_sem(course)
        is_retake_enrollment = bool(enr and enr.retake_semester)

        entry = {
            "course": course,
            "subject_code": norm_code,
            "semester": sem_code,
            "credits": course.credits,
            "summary": summary,
            "match_key": match_key,
            "gpa": summary["gpa"],
            "is_final_ready": summary["is_final_ready"],
            "is_superseded": False,
            "is_retake": is_retake_enrollment,
            "retaken_in": "",
            "is_confirmed": bool(enr and enr.is_confirmed),
            "published_count": sum(1 for c in components if c.is_published),
            "published_names": [c.name for c in components if c.is_published],
        }
        entries.append(entry)
        if entry["is_final_ready"] and entry["gpa"] is not None:
            completed_by_key.setdefault(match_key, []).append(entry)

    # Mark pending retakes if an earlier completed attempt shares the same subject_code
    for e in entries:
        if e["is_retake"] and not e["is_final_ready"]:
            for older in completed_by_key.get(e["match_key"], []):
                if older is not e:
                    older["retaken_in"] = e["semester"] or "another semester"

    # Mark superseded attempts and winning retake attempts
    retakes_replaced = 0
    for key, attempts in completed_by_key.items():
        if len(attempts) <= 1:
            continue
        if retake_policy == "latest":
            winner = attempts[-1]
        else:
            # Best GPA; ties go to the later attempt
            winner = max(
                enumerate(attempts),
                key=lambda pair: (pair[1]["gpa"], pair[0]),
            )[1]
        for idx, attempt in enumerate(attempts):
            if attempt is winner:
                if idx > 0:
                    attempt["is_retake"] = True
            else:
                attempt["is_superseded"] = True
                attempt["retaken_in"] = winner["semester"] or "another semester"
                retakes_replaced += 1

    # Group into semesters and compute per-semester SGPA + running cumulative CGPA
    buckets = {}
    for entry in entries:
        bucket_key = entry["semester"] or "unassigned"
        buckets.setdefault(bucket_key, []).append(entry)

    ordered_keys = [k for k in semester_order if k in buckets]
    if "unassigned" in buckets:
        ordered_keys.append("unassigned")

    semesters = []
    running_by_key = {}
    latest_semester = None
    latest_sgpa = None

    for key in ordered_keys:
        sem_entries = buckets[key]
        sem_completed = [
            e for e in sem_entries if e["is_final_ready"] and e["gpa"] is not None
        ]
        sgpa = calculate_cgpa(sem_completed)

        for e in sem_completed:
            prev = running_by_key.get(e["match_key"])
            if prev is None or retake_policy == "latest" or e["gpa"] >= prev["gpa"]:
                running_by_key[e["match_key"]] = e

        running_cgpa = calculate_cgpa(running_by_key.values())
        sem_credits = sum((e["credits"] for e in sem_entries), Decimal("0.0"))
        if sgpa is not None:
            latest_semester = key if key != "unassigned" else "Unassigned"
            latest_sgpa = sgpa

        year_num = int(key.split(".")[0]) if "." in key else 0
        semesters.append(
            {
                "code": key,
                "label": semester_labels.get(key, "Unassigned Semester"),
                "short_label": key if key != "unassigned" else "Unassigned",
                "year": year_num,
                "entries": sem_entries,
                "semester_credits": sem_credits,
                "sgpa": sgpa,
                "running_cgpa": running_cgpa,
            }
        )

    final_winners = list(running_by_key.values())
    cgpa = calculate_cgpa(final_winners)
    completed_credits = sum(
        (e["credits"] for e in final_winners if e["gpa"] > Decimal("0")),
        Decimal("0.0"),
    )
    attempted_credits = sum((e["credits"] for e in final_winners), Decimal("0.0"))

    return {
        "semesters": semesters,
        "years": [1, 2, 3, 4],
        "cgpa": cgpa,
        "completed_credits": completed_credits,
        "attempted_credits": attempted_credits,
        "unique_completed_count": len(final_winners),
        "total_courses": len(entries),
        "retakes_replaced": retakes_replaced,
        "latest_semester": latest_semester,
        "latest_sgpa": latest_sgpa,
        "retake_policy": retake_policy,
    }
