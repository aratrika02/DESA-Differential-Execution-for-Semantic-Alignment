from types import SimpleNamespace
from desa_obs import case, observe
from django.utils.datastructures import OrderedSet
from django.db.models.options import Options


class A:
    pass


class B:
    pass


A._meta = SimpleNamespace(get_parent_list=lambda: ['C', 'B'])
B._meta = SimpleNamespace(get_parent_list=lambda: ['D', 'C'])


def parent_list():
    fake = SimpleNamespace(parents={A: None, B: None})
    res = Options.get_parent_list(fake)
    return [getattr(x, '__name__', x) for x in res]


def reverse_after_add():
    s = OrderedSet()
    for item in ['A', 'B', 'A', 'C', 'B', 'D']:
        s.add(item)
    return list(reversed(s))


case('parent_list', lambda: parent_list())
case('reverse_after_add', lambda: reverse_after_add())
