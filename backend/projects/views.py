from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import TestPackage
from .models import Project
from .serializers import (
    CreateProjectSerializer,
    JoinProjectSerializer,
    TestPackageUploadSerializer,
)
from .services.package_service import (
    InvalidPackageError,
    build_file_tree,
    create_test_package,
)
from .services.compatibility_service import (
    analyze_test_package,
)
from .services.requirements_service import (
    RequirementsAnalysisError,
    analyze_package_requirements,
)


@api_view(["POST"])
def create_project(request):
    serializer = CreateProjectSerializer(
        data=request.data
    )

    serializer.is_valid(
        raise_exception=True
    )

    project = Project.objects.create(
        name=serializer.validated_data["name"],
        password=serializer.validated_data["password"],
    )

    request.session["active_project_id"] = project.id

    return Response(
        {
            "message": "Project created successfully.",
            "project": {
                "id": project.id,
                "name": project.name,
            },
        },
        status=status.HTTP_201_CREATED,
    )
    
@api_view(["POST"])
def join_project(request):
    serializer = JoinProjectSerializer(
        data=request.data
    )

    serializer.is_valid(
        raise_exception=True
    )

    name = serializer.validated_data["name"]
    password = serializer.validated_data["password"]

    try:
        project = Project.objects.get(
            name=name,
            password=password,
        )

    except Project.DoesNotExist:
        return Response(
            {
                "message": "Invalid project name or password."
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    request.session["active_project_id"] = project.id

    return Response(
        {
            "message": "Project access granted.",
            "project": {
                "id": project.id,
                "name": project.name,
            },
        },
        status=status.HTTP_200_OK,
    )
@api_view(["GET"])
def workspace(request):
    project_id = request.session.get(
        "active_project_id"
    )

    if not project_id:
        return Response(
            {
                "message": "No project is currently unlocked."
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        project = Project.objects.get(
            id=project_id
        )

    except Project.DoesNotExist:
        request.session.pop(
            "active_project_id",
            None,
        )

        return Response(
            {
                "message": "Project no longer exists."
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {
            "project": {
                "id": project.id,
                "name": project.name,
                "created_at": project.created_at,
                "updated_at": project.updated_at,
            }
        }
    )
    
@api_view(["POST"])
def leave_project(request):
    request.session.pop(
        "active_project_id",
        None,
    )

    return Response(
        {
            "message": "Project workspace locked."
        }
    )
    
@api_view(["POST"])
def upload_test_package(request):
    project_id = request.session.get(
        "active_project_id"
    )

    if not project_id:
        return Response(
            {
                "message": "No project is currently unlocked."
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    serializer = TestPackageUploadSerializer(
        data=request.data
    )

    serializer.is_valid(
        raise_exception=True
    )

    uploaded_file = serializer.validated_data[
        "file"
    ]

    try:
        package = create_test_package(
            project_id=project_id,
            uploaded_file=uploaded_file,
        )

    except InvalidPackageError as exc:
        return Response(
            {
                "message": str(exc)
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    discovered_files = (
        package.discovered_files.all()
    )

    tree = build_file_tree(
        discovered_files
    )

    return Response(
        {
            "message": "Test package uploaded successfully.",
            "package": {
                "id": package.id,
                "filename": package.original_filename,
                "version": package.version,
                "uploaded_at": package.uploaded_at,
            },
            "summary": {
                "file_count": discovered_files.count(),
            },
            "tree": tree,
        },
        status=status.HTTP_201_CREATED,
    )
    
@api_view(["POST"])
def analyze_package(request, package_id):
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

    try:
        compatibility, file_results = (
            analyze_test_package(
                project_id=project_id,
                package_id=package_id,
            )
        )

    except TestPackage.DoesNotExist:
        return Response(
            {
                "message": (
                    "Test package was not found "
                    "in the current project."
                )
            },
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {
            "message": (
                "Compatibility analysis completed."
            ),

            "package": {
                "id": compatibility.package.id,
                "version": (
                    compatibility.package.version
                ),
                "filename": (
                    compatibility
                    .package
                    .original_filename
                ),
            },

            "compatibility": {
                "status": compatibility.status,

                "python_file_count": (
                    compatibility
                    .python_file_count
                ),

                "analyzed_file_count": (
                    compatibility
                    .analyzed_file_count
                ),

                "parse_error_count": (
                    compatibility
                    .parse_error_count
                ),

                "selenium_detected": (
                    compatibility
                    .selenium_detected
                ),

                "pytest_detected": (
                    compatibility
                    .pytest_detected
                ),

                "unittest_detected": (
                    compatibility
                    .unittest_detected
                ),

                "browsers": (
                    compatibility.browsers
                ),

                "required_environment_variables": (
                    compatibility
                    .required_environment_variables
                ),

                "files_with_assertions": (
                    compatibility
                    .files_with_assertions
                ),

                "analyzer_version": (
                    compatibility
                    .analyzer_version
                ),
            },

            "files": [
                {
                    "path": (
                        result
                        .discovered_file
                        .relative_path
                    ),

                    "framework": (
                        result.framework
                    ),

                    "parse_success": (
                        result.parse_success
                    ),

                    "parse_error": (
                        result.parse_error
                    ),

                    "selenium": (
                        result.uses_selenium
                    ),

                    "pytest": (
                        result.uses_pytest
                    ),

                    "unittest": (
                        result.uses_unittest
                    ),

                    "browsers": (
                        result.browsers
                    ),

                    "assertions_detected": (
                        result
                        .assertions_detected
                    ),

                    "environment_variables": (
                        result
                        .environment_variables
                    ),

                    "test_functions": (
                        result.test_functions
                    ),

                    "result_reliability": (
                        result
                        .result_reliability
                    ),
                }
                for result in file_results
            ],
        },
        status=status.HTTP_200_OK,
    )

@api_view(["POST"])
def analyze_requirements(
    request,
    package_id,
):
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

    try:
        result = analyze_package_requirements(
            project_id=project_id,
            package_id=package_id,
        )

    except RequirementsAnalysisError as exc:
        return Response(
            {
                "message": str(exc)
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    package = result["package"]

    return Response(
        {
            "message": (
                "requirements.txt analyzed successfully."
            ),

            "package": {
                "id": package.id,
                "filename": (
                    package.original_filename
                ),
                "version": package.version,
            },

            "requirements_file": {
                "path": (
                    result[
                        "requirements_path"
                    ]
                ),
                "dependency_count": len(
                    result["requirements"]
                ),
            },

            "requirements": (
                result["requirements"]
            ),
        },
        status=status.HTTP_200_OK,
    )   