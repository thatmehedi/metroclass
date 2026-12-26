from datetime import date as dt_date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from courses.models import Course, Enrollment

from .models import AttendanceRecord, AttendanceSession
from .services import (
    get_attendance_component,
    sync_course_attendance_marks,
)

VALID_STATUSES = {
    AttendanceRecord.PRESENT,
    AttendanceRecord.LATE,
    AttendanceRecord.ABSENT,
}


def _course_att_redirect(course_id):
    return redirect(f"{reverse('course_detail', args=[course_id])}?tab=attendance")


@login_required
@require_POST
def save_attendance_session(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can take attendance.")
        return redirect("dashboard")
    if course.is_archived:
        messages.error(request, "Restore this course before taking attendance.")
        return _course_att_redirect(course.id)

    raw_date = (request.POST.get("date") or "").strip()
    try:
        session_date = dt_date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        messages.error(request, "Please select a valid date.")
        return _course_att_redirect(course.id)

    topic = (request.POST.get("topic") or "").strip()[:150]
    enrollments = list(
        Enrollment.objects.filter(course=course).select_related("student")
    )
    if not enrollments:
        messages.info(request, "No students are enrolled yet.")
        return _course_att_redirect(course.id)

    with transaction.atomic():
        session = AttendanceSession.objects.create(
            course=course,
            date=session_date,
            topic=topic,
            created_by=request.user,
        )
        records = []
        p_cnt = l_cnt = a_cnt = 0
        for e in enrollments:
            st = (request.POST.get(f"status_{e.student_id}") or AttendanceRecord.PRESENT).strip().upper()
            if st not in VALID_STATUSES:
                st = AttendanceRecord.PRESENT
            if st == AttendanceRecord.PRESENT:
                p_cnt += 1
            elif st == AttendanceRecord.LATE:
                l_cnt += 1
            else:
                a_cnt += 1
            records.append(
                AttendanceRecord(
                    session=session,
                    student=e.student,
                    status=st,
                )
            )
        AttendanceRecord.objects.bulk_create(records)
        sync_course_attendance_marks(course)

    messages.success(
        request,
        f"Attendance saved & marks synced ({p_cnt} Present, {l_cnt} Late, {a_cnt} Absent).",
    )
    return _course_att_redirect(course.id)


@login_required
def edit_attendance_session(request, session_id):
    session = get_object_or_404(
        AttendanceSession.objects.select_related("course"), id=session_id
    )
    course = session.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can edit attendance.")
        return redirect("dashboard")
    if course.is_archived:
        messages.error(request, "Restore this course before editing attendance.")
        return _course_att_redirect(course.id)

    enrollments = list(
        Enrollment.objects.filter(course=course)
        .select_related("student")
        .order_by("student__student_id", "student__username")
    )
    existing = {
        r.student_id: r.status
        for r in session.records.all()
    }

    if request.method == "POST":
        raw_date = (request.POST.get("date") or "").strip()
        try:
            session.date = dt_date.fromisoformat(raw_date) if raw_date else session.date
        except ValueError:
            messages.error(request, "Please select a valid date.")
            return redirect("attendance_edit_session", session_id=session.id)

        session.topic = (request.POST.get("topic") or "").strip()[:150]
        with transaction.atomic():
            session.save(update_fields=["date", "topic"])
            for e in enrollments:
                st = (request.POST.get(f"status_{e.student_id}") or AttendanceRecord.PRESENT).strip().upper()
                if st not in VALID_STATUSES:
                    st = AttendanceRecord.PRESENT
                AttendanceRecord.objects.update_or_create(
                    session=session,
                    student=e.student,
                    defaults={"status": st},
                )
            sync_course_attendance_marks(course)
        messages.success(request, f"Updated attendance & synced marks for {session.date}.")
        return _course_att_redirect(course.id)

    rows = [
        {"student": e.student, "status": existing.get(e.student_id, AttendanceRecord.PRESENT)}
        for e in enrollments
    ]
    return render(
        request,
        "attendance/edit_session.html",
        {
            "course": course,
            "session": session,
            "rows": rows,
            "active_course_id": course.id,
            "active_nav": "courses",
        },
    )


@login_required
@require_POST
def delete_attendance_session(request, session_id):
    session = get_object_or_404(
        AttendanceSession.objects.select_related("course"), id=session_id
    )
    course = session.course
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can delete attendance.")
        return redirect("dashboard")
    if course.is_archived:
        messages.error(request, "Restore this course before deleting attendance.")
        return _course_att_redirect(course.id)

    d = session.date
    with transaction.atomic():
        session.delete()
        sync_course_attendance_marks(course)
    messages.success(request, f"Deleted attendance session from {d} and updated marks.")
    return _course_att_redirect(course.id)


@login_required
@require_POST
def sync_attendance_to_marks(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if request.user.role != "teacher" or course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can sync attendance marks.")
        return redirect("dashboard")

    att_comp = get_attendance_component(course)
    if att_comp is None:
        messages.error(
            request,
            "This course has no 'Attendance' column in Marks. Add an 'Attendance' column first.",
        )
        return redirect(f"{reverse('course_detail', args=[course.id])}?tab=marks")

    if not AttendanceSession.objects.filter(course=course).exists():
        messages.info(request, "Take at least one attendance session before syncing marks.")
        return _course_att_redirect(course.id)

    with transaction.atomic():
        synced = sync_course_attendance_marks(course)

    messages.success(
        request,
        f"Synced attendance marks (/{att_comp.max_marks:.0f}) for {synced} student(s).",
    )
    return redirect(f"{reverse('course_detail', args=[course.id])}?tab=marks")
