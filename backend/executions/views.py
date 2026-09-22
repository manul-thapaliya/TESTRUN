from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView
from executions.serializers import (
    CreateTestRunSerializer,
    
)
from executions.services.test_run_service import (
    TestRunCreationError,
    create_test_run,
)
from .serializers import RunAttemptSerializer
from .services.run_attempt_service import (
    TestRunNotAccessibleError,
    prepare_run_attempt,
)

@api_view(["POST"])
def create_test_run_view(request):
    project_id = request.session.get(
        "active_project_id"
    )

    if not project_id:
        return Response(
            {
                "message": (
                    "No project is currently unlocked."
                )
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    serializer = CreateTestRunSerializer(
        data=request.data
    )

    serializer.is_valid(
        raise_exception=True
    )

    try:
        test_run = create_test_run(
            project_id=project_id,
            package_id=serializer.validated_data[
                "package_id"
            ],
            selection_type=serializer.validated_data[
                "selection_type"
            ],
            selected_path=serializer.validated_data[
                "path"
            ],
        )

    except TestRunCreationError as exc:
        return Response(
            {
                "message": str(exc)
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    selected_files = (
        test_run.selected_files
        .select_related("discovered_file")
        .all()
    )

    return Response(
        {
            "message": "TestRun created successfully.",

            "test_run": {
                "id": test_run.id,
                "package_id": test_run.package_id,
                "package_version": (
                    test_run.package.version
                ),
                "selection_type": (
                    test_run.selection_type
                ),
                "selected_path": (
                    test_run.selected_path
                ),
                "status": test_run.status,
                "file_count": (
                    selected_files.count()
                ),
                "created_at": (
                    test_run.created_at
                ),
            },

            "execution_plan": [
                {
                    "order": (
                        selected_file.execution_order
                    ),
                    "file_id": (
                        selected_file
                        .discovered_file
                        .id
                    ),
                    "path": (
                        selected_file
                        .discovered_file
                        .relative_path
                    ),
                }
                for selected_file in selected_files
            ],
        },
        status=status.HTTP_201_CREATED,
    )
    
class CreateRunAttemptView(APIView):
    def post(self, request, test_run_id):
        project_id = request.session.get(
            "active_project_id"
        )

        if not project_id:
            return Response(
                {
                    "detail": (
                        "No active project. "
                        "Create or join a project first."
                    )
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            attempt, execution_plan = prepare_run_attempt(
                test_run_id=test_run_id,
                project_id=project_id,
            )

        except TestRunNotAccessibleError as exc:
            return Response(
                {
                    "detail": str(exc),
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        response_data = {
            "attempt": RunAttemptSerializer(
                attempt
            ).data,

            "execution_plan": execution_plan,
        }

        if (
            attempt.status
            == attempt.Status.PREPARATION_FAILED
        ):
            return Response(
                response_data,
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        return Response(
            response_data,
            status=status.HTTP_201_CREATED,
        )    
    