from desa_obs import case, observe
import sys
sys.dont_write_bytecode = True

from django.utils.datastructures import OrderedSet


def reverse_after_edits():
    items = OrderedSet([4, 1, 9, 2])
    items.remove(1)
    items.add(1)
    items.discard(9)
    items.add(4)
    return list(reversed(items))


case('reverse_after_edits', lambda: reverse_after_edits())
