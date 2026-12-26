from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from django.utils import timezone

from courses.models import Enrollment
from gradebook.grading import ensure_course_grading_setup
from gradebook.models import AssessmentComponent, ComponentMark

from .models import AttendanceRecord, AttendanceSession


def _q2(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def get_attendance_component(course):
    """Return the course's protected Attendance marks component."""
    ensure_course_grading_setup(course)
    return course.assessment_components.filter(
        name__iexact="Attendance",
        category=AssessmentComponent.CONTINUOUS,
    ).first()


def sync_course_attendance_marks(course):
    """Automatically calculate & sync attendance sessions into the Marks Attendance column.

    Returns the number of students updated. If a course has zero attendance
    sessions, leaves any manually entered marks untouched and returns 0.
    """
    att_comp = get_attendance_component(course)
    if att_comp is None:
        return 0
    if not AttendanceSession.objects.filter(course=course).exists():
        return 0

    enrollments = list(
        Enrollment.objects.filter(course=course).select_related("student")
    )
    if not enrollments:
        return 0

    counts = {e.student_id: {"P": 0, "L": 0, "A": 0} for e in enrollments}
    for student_id, status in AttendanceRecord.objects.filter(
        session__course=course
    ).values_list("student_id", "status"):
        if student_id in counts:
            counts[student_id][status] += 1

    synced = 0
    for e in enrollments:
        c = counts[e.student_id]
        stats = compute_stats_from_counts(c["P"], c["L"], c["A"], att_comp.max_marks)
        if stats["mark"] is None:
            continue
        ComponentMark.objects.update_or_create(
            component=att_comp,
            student=e.student,
            defaults={"score": stats["mark"]},
        )
        synced += 1
    return synced


def round_up_half(value, max_marks):
    """Always round UP to the nearest 0.5 mark (e.g. 6.49 -> 6.50, 6.51 -> 7.00, 5.99 -> 6.00)."""
    dec = Decimal(value)
    max_dec = Decimal(max_marks)
    # Use small tolerance via quantize(0.0001) so exact floats like 6.000000 don't bump up.
    clean = dec.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    doubled = (clean * Decimal("2")).to_integral_value(rounding=ROUND_CEILING)
    rounded = (doubled / Decimal("2")).quantize(Decimal("0.01"))
    return min(rounded, max_dec.quantize(Decimal("0.01")))


def compute_stats_from_counts(present, late, absent, max_marks=Decimal("10.00")):
    """Compute attendance percentage & mark (Late = 0.5 present, rounded up to 0.5)."""
    total = present + late + absent
    if total <= 0:
        return {
            "present": 0,
            "late": 0,
            "absent": 0,
            "total": 0,
            "pct": 0,
            "mark": None,
        }
    effective = Decimal(present) + (Decimal(late) * Decimal("0.5"))
    ratio = effective / Decimal(total)
    pct = round(float(ratio * Decimal("100")))
    mark = round_up_half(ratio * Decimal(max_marks), max_marks)
    return {
        "present": present,
        "late": late,
        "absent": absent,
        "total": total,
        "pct": pct,
        "mark": mark,
    }


def build_course_attendance_context(course, user):
    """Build all context needed for the Attendance tab inside course_detail.html."""
    att_comp = get_attendance_component(course)
    max_marks = att_comp.max_marks if att_comp else Decimal("10.00")
    sessions = list(
        AttendanceSession.objects.filter(course=course)
        .prefetch_related("records")
        .order_by("-date", "-id")
    )

    base = {
        "att_today_date": timezone.localdate().strftime("%Y-%m-%d"),
        "att_total_sessions": len(sessions),
        "att_component": att_comp,
        "att_max_marks": max_marks,
    }

    if user.role == "teacher":
        enrollments = list(
            Enrollment.objects.filter(course=course)
            .select_related("student")
            .order_by("student__student_id", "student__username")
        )
        counts = {e.student_id: {"P": 0, "L": 0, "A": 0} for e in enrollments}
        session_summaries = []

        for session in sessions:
            p_cnt = l_cnt = a_cnt = 0
            for rec in session.records.all():
                if rec.status == AttendanceRecord.PRESENT:
                    p_cnt += 1
                elif rec.status == AttendanceRecord.LATE:
                    l_cnt += 1
                else:
                    a_cnt += 1
                if rec.student_id in counts:
                    counts[rec.student_id][rec.status] += 1
            total_rec = p_cnt + l_cnt + a_cnt
            rate_pct = (
                round(((p_cnt + l_cnt * 0.5) / total_rec) * 100)
                if total_rec > 0
                else 0
            )
            session_summaries.append(
                {
                    "session": session,
                    "present": p_cnt,
                    "late": l_cnt,
                    "absent": a_cnt,
                    "rate_pct": rate_pct,
                }
            )

        student_rows = []
        pct_sum = 0
        pct_count = 0
        for e in enrollments:
            c = counts[e.student_id]
            stats = compute_stats_from_counts(c["P"], c["L"], c["A"], max_marks)
            if stats["total"] > 0:
                pct_sum += stats["pct"]
                pct_count += 1
            student_rows.append({"student": e.student, "stats": stats})

        base["att_student_rows"] = student_rows
        base["att_sessions"] = session_summaries
        base["att_avg_pct"] = round(pct_sum / pct_count) if pct_count > 0 else 0
        return base

    # Student read-only view
    records_map = {
        r.session_id: r.status
        for r in AttendanceRecord.objects.filter(
            session__course=course, student=user
        )
    }
    p_cnt = l_cnt = a_cnt = 0
    history = []
    for session in sessions:
        st = records_map.get(session.id)
        if st == AttendanceRecord.PRESENT:
            p_cnt += 1
        elif st == AttendanceRecord.LATE:
            l_cnt += 1
        elif st == AttendanceRecord.ABSENT:
            a_cnt += 1
        if st is not None:
            history.append({"session": session, "status": st})

    base["att_my_stats"] = compute_stats_from_counts(p_cnt, l_cnt, a_cnt, max_marks)
    base["att_my_history"] = history
    return base
