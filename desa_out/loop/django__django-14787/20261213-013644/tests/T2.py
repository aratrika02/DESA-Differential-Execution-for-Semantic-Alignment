from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def run():
    class Test:
        def hello(self):
            "Say hello."
            return 'hello'

    original = Test.hello
    original.__module__ = 'example.views'
    doc = original.__doc__
    module = original.__module__
    qualname = original.__qualname__

    def decorate(func):
        @wraps(func)
        def inner(*args, **kwargs):
            observe('wrapper_name', inner.__name__)
            observe('wrapper_doc_matches', inner.__doc__ == doc)
            observe('wrapper_module_matches', inner.__module__ == module)
            observe('wrapper_qualname_matches', inner.__qualname__ == qualname)
            return func(*args, **kwargs)
        return inner

    Test.hello = method_decorator(decorate)(original)
    return Test().hello()


case('metadata_result', lambda: run())
