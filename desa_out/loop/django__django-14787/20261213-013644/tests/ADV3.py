from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def name_dec(func):
    @wraps(func)
    def inner(*args, **kwargs):
        return func.__name__ + ':' + func(*args, **kwargs)
    return inner


@method_decorator(name_dec, name='greet')
class Greeter:
    def greet(self, who):
        return 'hi ' + who


def bad_name():
    @method_decorator(name_dec, name='nope')
    class A:
        def greet(self):
            return 'x'


def non_callable():
    @method_decorator(name_dec, name='prop')
    class B:
        prop = 1


case('class_call', lambda: Greeter().greet('bob'))
case('bad_name', bad_name)
case('non_callable', non_callable)
observe('public_name', Greeter.greet.__name__)
