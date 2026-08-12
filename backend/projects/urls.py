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
]