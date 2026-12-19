from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def run(container):
    calls = []

    def marker(label):
        def decorate(func):
            @wraps(func)
            def inner(*args, **kwargs):
                calls.append(label)
                return func(*args, **kwargs)
            return inner
        return decorate

    class Test:
        @method_decorator(container((marker('first'), marker('second'))))
        def greet(self, who, *, punctuation):
            calls.append('method')
            return who + punctuation

    result = Test().greet('Django', punctuation='!')
    return {'calls': calls, 'result': result}


case('list_result', lambda: run(list))
case('tuple_result', lambda: run(tuple))
