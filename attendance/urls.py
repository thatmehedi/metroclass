from django.urls import path

from . import views

urlpatterns = [
    path(
        "course/<int:course_id>/save/",
        views.save_attendance_session,
        name="attendance_save_session",
    ),
    path(
        "course/<int:course_id>/sync-marks/",
        views.sync_attendance_to_marks,
        name="attendance_sync_marks",
    ),
    path(
        "session/<int:session_id>/edit/",
        views.edit_attendance_session,
        name="attendance_edit_session",
    ),
    path(
        "session/<int:session_id>/delete/",
        views.delete_attendance_session,
        name="attendance_delete_session",
    ),
]
