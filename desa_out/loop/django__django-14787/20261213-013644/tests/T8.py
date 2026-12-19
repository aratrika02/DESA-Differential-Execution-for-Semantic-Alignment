from desa_obs import case, observe

from django.utils.decorators import method_decorator


def decorate(wrapped):
    def inner(arg):
        return wrapped(arg)
    return inner


class BoundWrapper:
    def __init__(self, wrapped):
        self.wrapped = wrapped
        self.__name__ = wrapped.__name__

    def __call__(self, arg):
        return self.wrapped(arg)

    def __get__(self, instance, cls=None):
        return self


class DescriptorWrapper:
    def __init__(self, wrapped):
        self.wrapped = wrapped
        self.__name__ = wrapped.__name__

    def __get__(self, instance, cls=None):
        return BoundWrapper(self.wrapped.__get__(instance, cls))


def run():
    class Test:
        @method_decorator(decorate)
        @DescriptorWrapper
        def method(self, arg):
            return arg

    return Test().method(1)


case('descriptor_result', lambda: run())
