"""Stable public error type for local backup operations."""


class BackupError(RuntimeError):
    """A bounded operational failure safe to show in the local CLI."""
