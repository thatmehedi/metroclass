import calendar as py_calendar
from datetime import date, datetime, time as dt_time, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from courses.models import Assignment, Course
from quiz.models import Quiz

from .models import CalendarEvent

EVENT_TONE = {
    CalendarEvent.CLASS: "green",
    CalendarEvent.CT: "orange",
    CalendarEvent.EXAM: "red",
    CalendarEvent.DEADLINE: "blue",
    CalendarEvent.OTHER: "gray",
}
TYPE_LABELS = dict(CalendarEvent.TYPE_CHOICES)


def _safe_month_year(request, today):
    try:
        year = int(request.GET.get("year") or today.year)
        month = int(request.GET.get("month") or today.month)
        if not (2000 <= year <= 2100) or not (1 <= month <= 12):
            return today.year, today.month
        return year, month
    except (ValueError, TypeError):
        return today.year, today.month


def _month_redirect(year, month):
    return redirect(f"{reverse('calendar_month')}?year={year}&month={month}")


@login_required
def calendar_month(request):
    today = timezone.localdate()
    year, month = _safe_month_year(request, today)

    if month == 1:
        prev_year, prev_month = year - 1, 12
    else:
        prev_year, prev_month = year, month - 1
    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    is_teacher = request.user.role == "teacher"
    if is_teacher:
        courses = list(
            Course.objects.filter(teacher=request.user, is_archived=False).order_by("title")
        )
    else:
        courses = list(
            Course.objects.filter(
                enrollments__student=request.user, is_archived=False
            ).order_by("title")
        )

    course_ids = [c.id for c in courses]
    cal = py_calendar.Calendar(firstweekday=6)  # Sunday start (matches date picker)
    month_weeks = cal.monthdatescalendar(year, month)
    range_start = month_weeks[0][0]
    range_end = month_weeks[-1][-1]

    events_by_day = {}

    def _add_item(day, item):
        events_by_day.setdefault(day, []).append(item)

    if course_ids:
        # 1. Assignments in visible calendar range (with +/-1 day buffer for UTC/Asia/Dhaka boundary)
        assignments = Assignment.objects.filter(
            course_id__in=course_ids,
            due_date__date__gte=range_start - timedelta(days=1),
            due_date__date__lte=range_end + timedelta(days=1),
        ).select_related("course")
        for a in assignments:
            local_dt = timezone.localtime(a.due_date)
            if range_start <= local_dt.date() <= range_end:
                _add_item(
                    local_dt.date(),
                    {
                        "kind": "assignment",
                        "kind_label": "Assignment",
                        "title": a.title,
                        "course": a.course.title,
                        "date": local_dt.date(),
                        "time_str": local_dt.strftime("%I:%M %p"),
                        "sort_key": local_dt.time(),
                        "tone": "blue",
                        "url": reverse("assignment_detail", args=[a.id]),
                        "can_delete": False,
                        "id": a.id,
                        "notes": "",
                    },
                )

        # 2. Quizzes in visible calendar range (students see published only)
        quizzes_qs = Quiz.objects.filter(course_id__in=course_ids).select_related("course")
        if not is_teacher:
            quizzes_qs = quizzes_qs.filter(is_published=True)
        for q in quizzes_qs:
            anchor_dt = timezone.localtime(q.start_time or q.end_time)
            if range_start <= anchor_dt.date() <= range_end:
                _add_item(
                    anchor_dt.date(),
                    {
                        "kind": "quiz",
                        "kind_label": "Quiz",
                        "title": q.title,
                        "course": q.course.title,
                        "date": anchor_dt.date(),
                        "time_str": anchor_dt.strftime("%I:%M %p"),
                        "sort_key": anchor_dt.time(),
                        "tone": "purple",
                        "url": reverse("quiz_results" if is_teacher else "quiz_take", args=[q.id]),
                        "can_delete": False,
                        "id": q.id,
                        "notes": f"{q.duration_minutes} min",
                    },
                )

        # 3. Custom CalendarEvents
        custom_events = CalendarEvent.objects.filter(
            course_id__in=course_ids,
            event_date__gte=range_start,
            event_date__lte=range_end,
        ).select_related("course")
        for ev in custom_events:
            _add_item(
                ev.event_date,
                {
                    "kind": "event",
                    "kind_label": TYPE_LABELS.get(ev.event_type, "Event"),
                    "title": ev.title,
                    "course": ev.course.title,
                    "date": ev.event_date,
                    "time_str": ev.start_time.strftime("%I:%M %p") if ev.start_time else "All day",
                    "sort_key": ev.start_time or dt_time(0, 0),
                    "tone": EVENT_TONE.get(ev.event_type, "gray"),
                    "url": reverse("course_detail", args=[ev.course_id]),
                    "can_delete": is_teacher and ev.course.teacher_id == request.user.id,
                    "id": ev.id,
                    "notes": ev.notes,
                },
            )

    # Sort items inside each day chronologically
    for day in events_by_day:
        events_by_day[day].sort(key=lambda it: (it["sort_key"], it["title"].lower()))

    weeks = []
    for week in month_weeks:
        row = []
        for d in week:
            day_items = events_by_day.get(d, [])
            row.append(
                {
                    "date": d,
                    "iso": d.isoformat(),
                    "day": d.day,
                    "in_month": d.month == month,
                    "is_today": d == today,
                    "items": day_items,
                }
            )
        weeks.append(row)

    # Upcoming list (from today onwards, next 14 items across current visible range)
    upcoming_items = []
    for d in sorted(events_by_day.keys()):
        if d >= today and d.month == month:
            upcoming_items.extend(events_by_day[d])
    if not upcoming_items:
        # Show all items in viewed month if viewing a past month
        for d in sorted(events_by_day.keys()):
            if d.month == month:
                upcoming_items.extend(events_by_day[d])
    upcoming_items = upcoming_items[:12]

    month_name = py_calendar.month_name[month]
    return render(
        request,
        "classcalendar/calendar.html",
        {
            "active_nav": "calendar",
            "is_teacher": is_teacher,
            "courses": courses,
            "event_types": CalendarEvent.TYPE_CHOICES,
            "today_iso": today.isoformat(),
            "year": year,
            "month": month,
            "month_name": month_name,
            "prev_year": prev_year,
            "prev_month": prev_month,
            "next_year": next_year,
            "next_month": next_month,
            "weeks": weeks,
            "upcoming_items": upcoming_items,
        },
    )


@login_required
@require_POST
def create_event(request):
    if request.user.role != "teacher":
        messages.error(request, "Only teachers can add calendar events.")
        return redirect("calendar_month")

    course_id = request.POST.get("course_id")
    course = get_object_or_404(Course, id=course_id)
    if course.teacher_id != request.user.id:
        messages.error(request, "You can only add events to your own courses.")
        return redirect("calendar_month")
    if course.is_archived:
        messages.error(request, "Restore this course before adding calendar events.")
        return redirect("calendar_month")

    title = (request.POST.get("title") or "").strip()[:150]
    event_type = (request.POST.get("event_type") or CalendarEvent.CLASS).strip()
    if event_type not in TYPE_LABELS:
        event_type = CalendarEvent.OTHER

    raw_date = (request.POST.get("event_date") or "").strip()
    try:
        ev_date = date.fromisoformat(raw_date)
    except ValueError:
        messages.error(request, "Please select a valid date.")
        return redirect("calendar_month")

    raw_time = (request.POST.get("start_time") or "").strip()
    ev_time = None
    if raw_time:
        try:
            ev_time = datetime.strptime(raw_time, "%H:%M").time()
        except ValueError:
            messages.error(request, "Please select a valid time.")
            return _month_redirect(ev_date.year, ev_date.month)

    if not title:
        messages.error(request, "Please enter an event title.")
        return _month_redirect(ev_date.year, ev_date.month)

    notes = (request.POST.get("notes") or "").strip()[:500]
    CalendarEvent.objects.create(
        course=course,
        created_by=request.user,
        title=title,
        event_type=event_type,
        event_date=ev_date,
        start_time=ev_time,
        notes=notes,
    )
    messages.success(request, f"Added '{title}' to the calendar.")
    return _month_redirect(ev_date.year, ev_date.month)


@login_required
@require_POST
def delete_event(request, event_id):
    event = get_object_or_404(CalendarEvent.objects.select_related("course"), id=event_id)
    if request.user.role != "teacher" or event.course.teacher_id != request.user.id:
        messages.error(request, "Only this course's teacher can delete this event.")
        return redirect("calendar_month")
    if event.course.is_archived:
        messages.error(request, "Restore this course before deleting calendar events.")
        return _month_redirect(event.event_date.year, event.event_date.month)

    yr, mo = event.event_date.year, event.event_date.month
    title = event.title
    event.delete()
    messages.success(request, f"Removed '{title}' from the calendar.")
    return _month_redirect(yr, mo)
