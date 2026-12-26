from django.urls import path

from . import views

urlpatterns = [
    path("", views.gradebook_home, name="gradebook_home"),
    path("results/", views.student_results, name="student_results"),
    path("analytics/", views.analytics_dashboard, name="analytics_dashboard"),
    path("course/<int:course_id>/", views.course_marks, name="gradebook_course_marks"),
    path(
        "course/<int:course_id>/save/",
        views.save_course_marks,
        name="gradebook_save_marks",
    ),
    path(
        "course/<int:course_id>/config/",
        views.update_grading_config,
        name="gradebook_update_config",
    ),
    path(
        "course/<int:course_id>/group-rule/<str:group_key>/",
        views.update_group_rule,
        name="gradebook_update_group_rule",
    ),
    path(
        "course/<int:course_id>/components/add/",
        views.add_component,
        name="gradebook_add_component",
    ),
    path(
        "course/<int:course_id>/components/reorder/",
        views.reorder_components,
        name="gradebook_reorder_components",
    ),
    path(
        "components/<int:component_id>/toggle-publish/",
        views.toggle_component_publish,
        name="gradebook_toggle_publish",
    ),
    path(
        "components/<int:component_id>/toggle-ct/",
        views.toggle_component_ct_include,
        name="gradebook_toggle_ct",
    ),
    path(
        "components/<int:component_id>/delete/",
        views.delete_component,
        name="gradebook_delete_component",
    ),
]
