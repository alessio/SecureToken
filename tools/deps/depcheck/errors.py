"""The one error type of depcheck."""


class InputError(ValueError):
    """Input that cannot be checked: a missing or malformed file, or a field of the wrong type.

    The command line reports it and exits 2. A well-formed input that breaks a pin rule is a
    problem instead, returned in a list.
    """
