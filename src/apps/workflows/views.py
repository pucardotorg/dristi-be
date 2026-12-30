"""Task endpoints (spec 0041 #6).

Views read through ``selectors`` (already narrowed to what the caller may see)
and write through ``TaskService``. No endpoint completes a task: a user acts in
the module, and the module completes the task (§20.1).
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.api.errors import BusinessError
from apps.api.schema import error_responses
from apps.cases.selectors import task_case_summaries

from . import errors
from .models import CaseTaskUser
from .selectors import open_counts, tasks_for, visible_tasks
from .serializers import TaskCountsSerializer, TaskFilterSerializer, TaskSerializer
from .services.tasks import TaskService

# A task id is a UUID; the router routes nothing else to a task (as payments do).
UUID_REGEX = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"

_FILTER_PARAMS = [
    OpenApiParameter("category", OpenApiTypes.STR, description="Citizen-side category, e.g. SIGN."),
    OpenApiParameter("task", OpenApiTypes.STR, many=True, description="Repeatable task_key."),
    OpenApiParameter("status", OpenApiTypes.STR, description="Default OPEN."),
    OpenApiParameter("case", OpenApiTypes.UUID),
    OpenApiParameter("overdue", OpenApiTypes.BOOL),
    OpenApiParameter("mine", OpenApiTypes.BOOL, description="Only tasks the caller can act on."),
    OpenApiParameter("ordering", OpenApiTypes.STR, enum=["created_at", "due_date"]),
]


@extend_schema_view(
    list=extend_schema(parameters=_FILTER_PARAMS),
    counts=extend_schema(parameters=_FILTER_PARAMS, responses=TaskCountsSerializer),
    archive=extend_schema(
        request=None,
        responses={
            200: TaskSerializer,
            **error_responses(errors.NOT_TASK_USER, errors.TASK_NOT_OPEN),
        },
    ),
    restore=extend_schema(
        request=None,
        responses={
            200: TaskSerializer,
            **error_responses(errors.NOT_TASK_USER, errors.TASK_NOT_OPEN),
        },
    ),
)
class TaskViewSet(viewsets.GenericViewSet):
    """List the caller's tasks, count them, and archive or restore them (#6)."""

    serializer_class = TaskSerializer
    # Only a UUID routes to a task: any other id is a 404 (E00105), like a task
    # the caller cannot see, never a 400 from the UUID lookup.
    lookup_value_regex = UUID_REGEX

    def get_queryset(self):
        return visible_tasks(self.request.user)

    def _filters(self, request):
        data = request.query_params.dict()
        data["task"] = request.query_params.getlist("task")
        serializer = TaskFilterSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def list(self, request):
        """Tasks the caller can see, filtered and paginated (#6)."""
        queryset = tasks_for(request.user, self._filters(request))
        page = self.paginate_queryset(queryset)
        rows = page if page is not None else list(queryset)
        summaries = task_case_summaries({task.case_id for task in rows})
        data = TaskSerializer(rows, many=True, context={"summaries": summaries}).data
        if page is not None:
            return self.get_paginated_response(data)
        return Response(data)

    @action(detail=False, methods=["get"])
    def counts(self, request):
        """Open counts per ``task_key`` and per ``category`` (#6)."""
        return Response(open_counts(request.user, self._filters(request)))

    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        """Put the caller's open task away (``OPEN -> ARCHIVED``)."""
        task = TaskService.archive(self._user_task_or_error(request, pk), actor=request.user)
        return Response(self._one(request, task))

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        """Bring the caller's archived task back (``ARCHIVED -> OPEN``)."""
        task = TaskService.restore(self._user_task_or_error(request, pk), actor=request.user)
        return Response(self._one(request, task))

    def _user_task_or_error(self, request, pk):
        """Return a task the caller is a user of.

        404 ``E00105`` when the caller cannot see it; 403 ``E08010`` when they
        see it but are not one of its users (#6).
        """
        task = visible_tasks(request.user).filter(pk=pk).first()
        if task is None:
            raise NotFound("Task not found.")
        if not CaseTaskUser.objects.filter(task=task, user=request.user).exists():
            raise BusinessError(errors.NOT_TASK_USER)
        return task

    def _one(self, request, task):
        task = visible_tasks(request.user).get(pk=task.pk)
        summaries = task_case_summaries([task.case_id])
        return TaskSerializer(task, context={"summaries": summaries}).data
