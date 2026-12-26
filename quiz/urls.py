from django.urls import path

from . import views

urlpatterns = [
    path("course/<int:course_id>/create/", views.create_quiz, name="quiz_create"),
    path("<int:quiz_id>/", views.take_quiz, name="quiz_take"),
    path("<int:quiz_id>/results/", views.quiz_results, name="quiz_results"),
    path("<int:quiz_id>/extend-time/", views.extend_quiz_time, name="quiz_extend_time"),
    path("<int:quiz_id>/toggle-publish/", views.toggle_quiz_publish, name="quiz_toggle_publish"),
    path("<int:quiz_id>/delete/", views.delete_quiz, name="quiz_delete"),
]
