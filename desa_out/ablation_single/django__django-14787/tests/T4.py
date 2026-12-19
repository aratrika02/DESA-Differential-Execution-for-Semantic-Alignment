from desa_obs import case, observe
from functools import wraps

from django.utils.decorators import method_decorator


def named_layer(label):
    def decorate(func):
        @wraps(func)
        def inner(*args, **kwargs):
            return [f'{label}:{func.__name__}'] + func(*args, **kwargs)
        return inner
    return decorate


class Speaker:
    @method_decorator([named_layer('first'), named_layer('second')])
    def speak(self, text):
        return [text]


case('list_call', lambda: Speaker().speak('hello'))
