from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def simple_dec(func):
    def wrapper(arg):
        return func('test:' + arg)
    return wraps(func)(wrapper)


def run():
    class Test:
        @method_decorator(simple_dec)
        def say(self, arg):
            return arg

    return Test().say('hello')


case('single_argument_result', lambda: run())
