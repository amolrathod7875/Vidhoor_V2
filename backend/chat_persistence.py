"""Errors shared by the chat persistence backends."""


class SessionOwnershipError(Exception):
    """The requested session is unavailable to this user."""
