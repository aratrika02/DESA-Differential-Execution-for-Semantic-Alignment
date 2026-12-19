from desa_obs import case, observe
from django.utils.decorators import method_decorator


def tag(label):
    def decorate(func):
        def inner(arg, *, prefix):
            return [label] + func(arg, prefix=prefix)
        return inner
    return decorate


def run(sequence):
    @method_decorator(sequence, name='method')
    class Demo:
        def method(self, arg, *, prefix):
            return [f'{prefix}:{arg}']

    return Demo().method(3, prefix='method')


case('tuple_order', lambda: run((tag('first'), tag('second'))))
case('list_order', lambda: run([tag('first'), tag('second')]))
