from django.contrib import admin

from .models import AssessmentComponent, ComponentMark, CourseGradingConfig


@admin.register(CourseGradingConfig)
class CourseGradingConfigAdmin(admin.ModelAdmin):
    list_display = ("course", "ct_policy", "ct_max_marks", "updated_at")
    list_filter = ("ct_policy",)


@admin.register(AssessmentComponent)
class AssessmentComponentAdmin(admin.ModelAdmin):
    list_display = ("course", "name", "category", "max_marks", "is_published", "order")
    list_filter = ("category", "is_published", "course")
    search_fields = ("name", "course__title")


@admin.register(ComponentMark)
class ComponentMarkAdmin(admin.ModelAdmin):
    list_display = ("component", "student", "score", "updated_at")
    list_filter = ("component__course", "component__category")
    search_fields = ("student__username", "student__first_name", "component__name")
