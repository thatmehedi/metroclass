from django.urls import path

from . import views

urlpatterns = [
    path("", views.calendar_month, name="calendar_month"),
    path("event/create/", views.create_event, name="calendar_create_event"),
    path("event/<int:event_id>/delete/", views.delete_event, name="calendar_delete_event"),
]
