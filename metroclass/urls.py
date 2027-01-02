"""
URL configuration for metroclass project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.views.generic import RedirectView
from core import views

urlpatterns = [
    path("favicon.ico", RedirectView.as_view(url="/static/core/images/logofortab.png", permanent=True)),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("courses/", include("courses.urls")),
    path("notifications/", include("notifications.urls")),
    path("gradebook/", include("gradebook.urls")),
    path("attendance/", include("attendance.urls")),
    path("quiz/", include("quiz.urls")),
    path("calendar/", include("classcalendar.urls")),
    path("search/", views.global_search, name="global_search"),
    path("preview/<str:kind>/<int:obj_id>/", views.pdf_preview, name="pdf_preview"),
    path("preview/<str:kind>/<int:obj_id>/file/", views.pdf_file_stream, name="pdf_file_stream"),
    path("", views.home, name="home"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
