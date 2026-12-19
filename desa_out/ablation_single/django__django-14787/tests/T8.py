from desa_obs import case, observe
from django.utils.decorators import method_decorator


def original_dec(wrapped):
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


class Test:
    @method_decorator(original_dec)
    @DescriptorWrapper
    def method(self, arg):
        return arg


case('descriptor_call', lambda: Test().method(1))
