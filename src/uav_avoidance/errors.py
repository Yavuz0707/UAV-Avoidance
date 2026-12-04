"""Errors shared by simulation records and readers."""


class InvalidRecordError(ValueError):
    """A simulation record has an invalid value or inconsistent fields."""


class DataUnavailableError(RuntimeError):
    """The requested data is unavailable from the reader."""


class ReadTimeoutError(TimeoutError):
    """The reader could not complete the request before its deadline."""
