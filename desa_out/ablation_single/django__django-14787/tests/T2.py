from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def named(func):
    name = func.__name__

    @wraps(func)
    def inner(value, *, suffix):
        return [name, func(value, suffix=suffix)]
    return inner


def run():
    @method_decorator(named, name='render')
    class View:
        def __init__(self, prefix):
            self.prefix = prefix

        def render(self, value, *, suffix):
            return f'{self.prefix}:{value}{suffix}'

    return View('instance').render(7, suffix='!')


case('named_call', lambda: run())
