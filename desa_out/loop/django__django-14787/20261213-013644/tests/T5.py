from desa_obs import case, observe

from django.utils.decorators import method_decorator


def decorate(func):
    func.x = 1
    return func


def run():
    class Test:
        @method_decorator(decorate)
        def method(self):
            return True

    obj = Test()
    observe('bound_x', obj.method.x)
    return obj.method()


case('setter_result', lambda: run())
