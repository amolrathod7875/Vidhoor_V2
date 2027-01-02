"""Celery process entry point."""

from workers import create_celery

app = create_celery()
