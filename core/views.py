import mimetypes
import os

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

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


def home(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    return render(request, "core/home.html")


def _has_course_access(user, course):
    if user.role == "teacher":
        return course.teacher_id == user.id
    return Enrollment.objects.filter(course=course, student=user).exists()


def _resolve_preview_target(user, kind, obj_id):
    """Resolve and authorize a lecture file, assignment resource, or submission.

    Returns (dict | None, error_message, redirect_url).
    """
    if kind == "material":
        obj = get_object_or_404(StudyMaterial.objects.select_related("course"), id=obj_id)
        course = obj.course
        if not _has_course_access(user, course):
            return None, "You do not have access to this file.", reverse("dashboard")
        return {
            "file_field": obj.file,
            "title": obj.title,
            "subtitle": f"{course.title} · Lecture",
            "back_url": reverse("course_detail", args=[course.id]),
            "course_id": course.id,
        }, None, None
    if kind == "assignment":
        obj = get_object_or_404(Assignment.objects.select_related("course"), id=obj_id)
        course = obj.course
        if not _has_course_access(user, course):
            return None, "You do not have access to this file.", reverse("dashboard")
        return {
            "file_field": obj.resource_file,
            "title": obj.title,
            "subtitle": f"{course.title} · Assignment Resource",
            "back_url": reverse("assignment_detail", args=[obj.id]),
            "course_id": course.id,
        }, None, None
    if kind == "submission":
        obj = get_object_or_404(
            Submission.objects.select_related("assignment", "assignment__course", "student"),
            id=obj_id,
        )
        course = obj.assignment.course
        is_owner = user.role == "student" and obj.student_id == user.id
        is_teacher = user.role == "teacher" and course.teacher_id == user.id
        if not (is_owner or is_teacher):
            return None, "You do not have access to this submission.", reverse("dashboard")
        return {
            "file_field": obj.file,
            "title": f"{obj.student.display_name} — {obj.assignment.title}",
            "subtitle": f"{course.title} · Submission",
            "back_url": (
                reverse("view_submissions", args=[obj.assignment_id])
                if is_teacher
                else reverse("assignment_detail", args=[obj.assignment_id])
            ),
            "course_id": course.id,
        }, None, None
    return None, "Invalid file preview request.", reverse("dashboard")


@login_required
def pdf_preview(request, kind, obj_id):
    """Secure inline PDF.js preview for lecture files, assignment resources, and submissions."""
    target, err, redirect_to = _resolve_preview_target(request.user, kind, obj_id)
    if err:
        messages.error(request, err)
        return redirect(redirect_to)

    file_field = target["file_field"]
    if not file_field:
        messages.error(request, "No file is attached to this item.")
        return redirect(target["back_url"])

    filename = os.path.basename(file_field.name)
    is_pdf = filename.lower().endswith(".pdf")
    file_exists = bool(file_field.name and file_field.storage.exists(file_field.name))
    stream_url = reverse("pdf_file_stream", args=[kind, obj_id])

    return render(
        request,
        "core/pdf_preview.html",
        {
            "title": target["title"],
            "subtitle": target["subtitle"],
            "filename": filename,
            "file_url": stream_url,
            "download_url": f"{stream_url}?download=1",
            "is_pdf": is_pdf,
            "file_exists": file_exists,
            "back_url": target["back_url"],
            "active_course_id": target["course_id"],
            "active_nav": "courses",
        },
    )


@login_required
def pdf_file_stream(request, kind, obj_id):
    """Serve an authorized file even when DEBUG=False (Render / Gunicorn)."""
    target, err, _ = _resolve_preview_target(request.user, kind, obj_id)
    if err:
        raise Http404(err)

    file_field = target["file_field"]
    if not file_field or not file_field.storage.exists(file_field.name):
        raise Http404("File not found on server.")

    filename = os.path.basename(file_field.name)
    content_type, _ = mimetypes.guess_type(filename)
    as_attachment = request.GET.get("download") == "1"
    response = FileResponse(
        file_field.open("rb"),
        as_attachment=as_attachment,
        filename=filename,
        content_type=content_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _token_q(query, fields):
    """Build an AND-of-ORs Q object so multi-word queries match naturally."""
    tokens = [t for t in query.split() if t][:6]
    combined = Q()
    for token in tokens:
        term_q = Q()
        for field in fields:
            term_q |= Q(**{f"{field}__icontains": token})
        combined &= term_q
    return combined


@login_required
def global_search(request):
    """Full-text search across courses, lectures, announcements, assignments, quizzes, and events."""
    query = (request.GET.get("q") or "").strip()[:100]
    active_type = (request.GET.get("type") or "all").strip().lower()
    valid_types = {"all", "courses", "materials", "announcements", "assignments", "quizzes", "events"}
    if active_type not in valid_types:
        active_type = "all"

    is_teacher = request.user.role == "teacher"
    if is_teacher:
        base_courses = Course.objects.filter(teacher=request.user)
    else:
        base_courses = Course.objects.filter(enrollments__student=request.user).distinct()

    results = {
        "courses": [],
        "materials": [],
        "announcements": [],
        "assignments": [],
        "quizzes": [],
        "events": [],
    }

    if query:
        course_ids = list(base_courses.values_list("id", flat=True))

        results["courses"] = list(
            base_courses.filter(
                _token_q(query, ["title", "subject_code", "description"])
            ).order_by("is_archived", "title")[:20]
        )

        if course_ids:
            results["materials"] = list(
                StudyMaterial.objects.filter(course_id__in=course_ids)
                .filter(_token_q(query, ["title"]))
                .select_related("course")
                .order_by("-uploaded_at")[:20]
            )
            results["announcements"] = list(
                Announcement.objects.filter(course_id__in=course_ids)
                .filter(_token_q(query, ["title", "message"]))
                .select_related("course")
                .order_by("-created_at")[:20]
            )
            results["assignments"] = list(
                Assignment.objects.filter(course_id__in=course_ids)
                .filter(_token_q(query, ["title", "instructions"]))
                .select_related("course")
                .order_by("-due_date")[:20]
            )
            quizzes_qs = Quiz.objects.filter(course_id__in=course_ids).filter(
                _token_q(query, ["title", "instructions"])
            )
            if not is_teacher:
                quizzes_qs = quizzes_qs.filter(is_published=True)
            results["quizzes"] = list(
                quizzes_qs.select_related("course").order_by("-created_at")[:20]
            )
            results["events"] = list(
                CalendarEvent.objects.filter(course_id__in=course_ids)
                .filter(_token_q(query, ["title", "notes"]))
                .select_related("course")
                .order_by("-event_date")[:20]
            )

    counts = {k: len(v) for k, v in results.items()}
    total_count = sum(counts.values())

    return render(
        request,
        "core/search.html",
        {
            "query": query,
            "active_type": active_type,
            "is_teacher": is_teacher,
            "results": results,
            "counts": counts,
            "total_count": total_count,
            "active_nav": "search",
        },
    )
