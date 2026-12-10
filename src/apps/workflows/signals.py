"""Signals the task store emits (spec 0041 #4, #8).

Both are sent with ``transaction.on_commit`` from ``TaskService``, so a
receiver runs only once the action that changed the task has committed. The
signing SMS listens for ``task_opened``.
"""

from django.dispatch import Signal

# kwargs: task (the CaseTask just opened)
task_opened = Signal()
# kwargs: task (the CaseTask just completed or expired)
task_closed = Signal()
