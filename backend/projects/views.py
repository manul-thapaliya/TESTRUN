from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Project
from .serializers import (
    CreateProjectSerializer,
    JoinProjectSerializer,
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
    