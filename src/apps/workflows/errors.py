"""Pending-task store error codes (domain 08, spec 0000 section 9, spec 0041 #6).

Numbers follow 0011 #9.5, so the engine reuses them when it lands.
"""

from apps.api.errors import define

# Archive or restore by someone who sees the task but is not one of its users
# (#6). The engine later reports claiming with the same code.
NOT_TASK_USER = define(
    "E08010", "You are not one of this task's users.", status=403
)
# Archive of a task that is not open; restore of one that is not archived (#6).
TASK_NOT_OPEN = define(
    "E08011", "This task is not in a state this action can start from.", status=409
)
