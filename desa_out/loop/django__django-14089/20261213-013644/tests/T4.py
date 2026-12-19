from desa_obs import case, observe
from django.utils.datastructures import OrderedSet


def reverse_after_edits():
    items = OrderedSet([10, 40, 20, 30])
    items.remove(40)
    items.discard(20)
    items.add(50)
    items.add(40)
    items.add(10)
    return list(reversed(items))


case('reverse_after_edits', lambda: reverse_after_edits())
