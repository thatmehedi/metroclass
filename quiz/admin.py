from django.contrib import admin

from .models import Quiz, QuizAnswer, QuizQuestion, QuizSubmission


class QuizQuestionInline(admin.TabularInline):
    model = QuizQuestion
    extra = 0


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ("title", "course", "duration_minutes", "due_date", "is_published")
    list_filter = ("is_published", "course")
    inlines = [QuizQuestionInline]


@admin.register(QuizSubmission)
class QuizSubmissionAdmin(admin.ModelAdmin):
    list_display = ("quiz", "student", "mcq_score", "written_score", "total_score", "is_graded")
    list_filter = ("is_graded", "quiz")
    search_fields = ("student__username", "quiz__title")
