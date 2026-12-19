from desa_obs import case, observe
from functools import wraps
from inspect import unwrap

from django.utils.decorators import method_decorator


def publish(func):
    @wraps(func)
    def inner(*args, **kwargs):
        return func(*args, **kwargs)
    inner.myattr = True
    return inner


def run():
    class Test:
        def hello(self):
            "A method."
            return 'hello'

    original = Test.hello
    Test.hello = method_decorator(publish)(original)
    observe('class_marker', getattr(Test.hello, 'myattr', None))
    observe('bound_marker', getattr(Test().hello, 'myattr', None))
    observe('public_name', Test.hello.__name__)
    observe('public_doc', Test.hello.__doc__)
    observe('unwraps_to_original', unwrap(Test.hello) is original)


case('public_method', lambda: run())
