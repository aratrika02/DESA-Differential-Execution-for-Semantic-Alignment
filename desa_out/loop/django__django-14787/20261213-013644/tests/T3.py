from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def capture_name(func):
    name = getattr(func, '__name__', '<missing>')

    @wraps(func)
    def inner(*args, **kwargs):
        observe('captured_name', name)
        return func(*args, **kwargs)
    return inner


def run():
    @method_decorator(capture_name, name='greet')
    class Test:
        prefix = 'Hi, '

        def greet(self, who, *, punctuation):
            return self.prefix + who + punctuation

    return Test().greet('Django', punctuation='!')


case('greet_result', lambda: run())
