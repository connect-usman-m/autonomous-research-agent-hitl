class RunNotFound(Exception):
    """No run with this id exists."""


class RunConflict(Exception):
    """The run exists but is in the wrong state for this action."""