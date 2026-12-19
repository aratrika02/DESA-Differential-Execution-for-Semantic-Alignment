from desa_obs import case, observe
from functools import wraps
from inspect import unwrap

from django.utils.decorators import method_decorator


def mark(func):
    @wraps(func)
    def inner(*args, **kwargs):
        return func(*args, **kwargs)
    inner.marked = True
    return inner


class Example:
    def greet(self):
        """A greeting."""
        return 'hello'

    original = greet
    greet = method_decorator(mark)(greet)


case('public_metadata', lambda: [Example.greet.__name__, Example.greet.__doc__])
case('public_markers', lambda: [Example.greet.marked, Example().greet.marked])
case('unwraps_to_original', lambda: unwrap(Example.greet) is Example.original)
