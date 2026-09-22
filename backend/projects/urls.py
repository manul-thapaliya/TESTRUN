from django.urls import path

from . import views


urlpatterns = [
    path(
        "create/",
        views.create_project,
    ),
    path(
        "join/",
        views.join_project,
    ),
    path(
        "workspace/",
        views.workspace,
    ),
    path(
        "leave/",
        views.leave_project,
    ),
    
    path(
    "packages/upload/",
    views.upload_test_package,
    name="upload-test-package",
),
path(
    "packages/<int:package_id>/analyze/",
    views.analyze_package,
    name="analyze-package",
),
path(
    "packages/<int:package_id>/requirements/analyze/",
    views.analyze_requirements,
    name="analyze-requirements",
),
]