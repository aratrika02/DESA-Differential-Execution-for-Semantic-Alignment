from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def report(func):
    @wraps(func)
    def inner():
        observe('wrapper_name', inner.__name__)
        observe('wrapper_has_method_qualname', inner.__qualname__ == 'Sample.hello')
        observe('wrapper_has_method_doc', inner.__doc__ == 'Greets a caller.')
        observe('wrapper_has_method_module', inner.__module__ == 'sample.views')
        return func()
    return inner


class Sample:
    def hello(self):
        """Greets a caller."""
        return 'hello'

    hello.__module__ = 'sample.views'
    hello = method_decorator(report)(hello)


case('method_result', lambda: Sample().hello())
