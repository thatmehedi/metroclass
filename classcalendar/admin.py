from django.contrib import admin

from .models import CalendarEvent


@admin.register(CalendarEvent)
class CalendarEventAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "event_type", "event_date", "start_time")
    list_filter = ("event_type", "event_date", "course")
    search_fields = ("title", "course__title", "notes")
