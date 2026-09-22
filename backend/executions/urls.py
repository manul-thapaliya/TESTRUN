from django.urls import path

from . import views
from .views import (
    CreateRunAttemptView,
)


urlpatterns = [
    path(
        "test-runs/",
        views.create_test_run_view,
        name="create-test-run",
    ),
    path(
    "test-runs/<int:test_run_id>/attempts/",
    CreateRunAttemptView.as_view(),
    name="create-run-attempt",
),
    
]