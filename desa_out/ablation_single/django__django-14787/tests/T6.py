from desa_obs import case, observe
from django.utils.decorators import method_decorator


def decorate(func):
    func.x = 1
    return func


class Example:
    @method_decorator(decorate)
    def method(self):
        return True


case('bound_attribute', lambda: Example().method.x)
case('setter_call', lambda: Example().method())
