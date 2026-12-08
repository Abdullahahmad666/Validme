"""Celery tasks of the analytics app (autodiscovered from here)."""

from analytics.posthog import send_event  # noqa: F401 - registers the task with the worker
