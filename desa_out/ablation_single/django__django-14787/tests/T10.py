from desa_obs import case, observe
from django.utils.decorators import method_decorator


def passthrough(func):
    return func


class Target:
    value = 1

    def method(self):
        return 'ok'


case('missing_name', lambda: method_decorator(passthrough)(Target))
case('unknown_method', lambda: method_decorator(passthrough, name='absent')(Target))
case('noncallable_target', lambda: method_decorator(passthrough, name='value')(Target))
