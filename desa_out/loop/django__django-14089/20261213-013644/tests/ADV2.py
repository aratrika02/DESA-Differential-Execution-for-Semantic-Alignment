from types import SimpleNamespace
from desa_obs import case, observe
from django.utils.datastructures import OrderedSet
from django.db.models.options import Options


def parent_list():
    def mk(name, ancestors):
        return SimpleNamespace(
            name=name,
            _meta=SimpleNamespace(get_parent_list=lambda: list(ancestors)),
        )
    # Parents are 'A' and 'B'. A has ancestors ['C', 'B'] and B has ['D', 'C'].
    a = mk('A', ['C', 'B'])
    b = mk('B', ['D', 'C'])
    fake = SimpleNamespace(parents={a: None, b: None})
    res = Options.get_parent_list(fake)
    return [x.name if hasattr(x, 'name') else x for x in res]


def reverse_from_dict():
    s = OrderedSet({'x': 1, 'y': 2, 'z': 3})
    return list(reversed(s))


case('parent_list', lambda: parent_list())
case('reverse_from_dict', lambda: reverse_from_dict())
case('forward_dict', lambda: list(OrderedSet({'x': 1, 'y': 2, 'z': 3})))
